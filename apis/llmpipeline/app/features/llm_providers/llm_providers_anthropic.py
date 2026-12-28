import json
import time
from datetime import datetime, timezone

import anthropic
from fastapi import HTTPException

from app.core.byok_usage_manager import ByokUsageManager
from app.core.config import settings
from app.core.credit_manager import CreditManagerService
from app.core.logger import log_exception, logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credit_utils import agent_has_fixed_credits
from app.features.litellm.core.credentials import is_byok, resolve_credential_name
from app.features.llm_providers.anthropic_sdk import (
    GENERATION_TIMEOUT_SECONDS,
    build_client,
    readable_error,
    split_data_uri,
)
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.features.llm_providers.llm_providers_schemas import (
    LLMChunkResponse,
    LLMRequest,
    LLMResponse,
)
from app.features.llm_providers.llm_providers_utils import extract_json_from_llm_response
from app.utils.file_converter_utils import file_to_base64

from .llm_providers_base import BaseLLMProvider

_STREAM_USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
    "reasoning_tokens",
)


def _merge_stream_usage(response_data: dict, usage: dict) -> dict:
    current = response_data.get("usage") or {}
    merged = {field: current.get(field) or 0 for field in _STREAM_USAGE_FIELDS}
    for field in _STREAM_USAGE_FIELDS:
        value = usage.get(field)
        if value is not None:
            merged[field] = value
    return {**response_data, "usage": merged}


class AnthropicProvider(BaseLLMProvider):
    def __init__(
        self,
        api_url: str = settings.CLAUDE_API_URL,
        api_key: str = settings.CLAUDE_API_KEY,
        anthropic_version: str = settings.CLAUDE_VERSION,
    ):
        self._default_api_url = api_url
        self.api_url = api_url
        self.api_key = api_key
        self.anthropic_version = anthropic_version

    def _apply_byok_credential(self, credential_data: dict, credential_name: str) -> None:
        api_key = credential_data.get("ApiKey")
        if not api_key:
            raise HTTPException(
                status_code=400,
                detail=f"BYOK credential '{credential_name}' is missing an API key.",
            )
        self.api_url = (
            credential_data.get("Url")
            or credential_data.get("Host")
            or self._default_api_url
        )
        self.api_key = api_key

    def _apply_credentials(self, llm_request: LLMRequest, user: User, *, streaming: bool) -> None:
        if is_byok(llm_request.credential_name):
            credential = VaultCredentialManager().get_vault_credential_secret_by_name(
                credential=llm_request.credential_name,
                jwt=user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
                provider=llm_request.provider,
                model=llm_request.model,
                capability="text",
            )
            if credential:
                self._apply_byok_credential(credential.get("data") or credential, llm_request.credential_name)
                return
            if streaming:
                detail = (
                    f"No valid credentials found for the provided credential '{llm_request.credential_name}'. "
                    "Verify the provider and that you have it in the current environment."
                )
            else:
                detail = (
                    f"No valid credentials found for the provided credential '{llm_request.credential_name}'. "
                    f"Verify the name and that you have access in the '{user.env_type}' environment."
                )
            raise HTTPException(status_code=400, detail=detail)

        if not CreditManagerService().has_sufficient_credits(task="anthropic", jwt=user.access_token):
            raise HTTPException(status_code=400, detail="Insufficient credits to continue. Please top up your credits.")

    async def generate_llm_response(self, llm_request: LLMRequest, user: User):
        logger.debug(f"[NO STREAMING] Prompt sent to Anthropic provider with model: {llm_request.model}")
        self._apply_credentials(llm_request, user, streaming=False)

        response_data = {}
        default_llm_response_obj = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()
        request_params = self._create_request_params(llm_request)

        try:
            async with build_client(
                self.api_key,
                self.api_url,
                GENERATION_TIMEOUT_SECONDS,
                anthropic_version=self.anthropic_version,
            ) as client:
                response = await client.messages.create(**request_params)
                response_data = self._normalize_response_data(response.model_dump(mode="json"))
                logger.debug("Anthropic response data:\n%s", json.dumps(response_data, indent=2))
                raw_output = self._extract_output_text_from_response(response_data)
                output = extract_json_from_llm_response(raw_output) if llm_request.is_json_output else raw_output
                return self._create_final_llm_response(
                    llm_request,
                    default_llm_response_obj,
                    start_time,
                    output,
                    user.access_token,
                    response_data,
                    user.space_id,
                )
        except Exception as e:
            error_context = ""
            if isinstance(response_data, dict):
                error_context = response_data.get("error", "")
            log_exception(logger, e, "Anthropic llm transactional request error: ", error_context)
            default_llm_response_obj.status = "failed"
            default_llm_response_obj.finish_reason = "error"
            default_llm_response_obj.error = readable_error(e, self.api_key)
            default_llm_response_obj.created_on = datetime.now(timezone.utc)
            default_llm_response_obj.time_taken = round(time.perf_counter() - start_time, 2)
            return default_llm_response_obj

    async def stream_llm_response(self, llm_request: LLMRequest, job_id: str, user: User):
        logger.debug(f"[STREAMING] Prompt sent to Anthropic provider with model: {llm_request.model}")
        self._apply_credentials(llm_request, user, streaming=True)

        chunk_response = LLMChunkResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
        )
        buffer_output = ""
        default_llm_response_obj = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()
        request_params = self._create_request_params(llm_request)
        request_params["stream"] = True
        response_data = {}

        try:
            async with build_client(
                self.api_key,
                self.api_url,
                GENERATION_TIMEOUT_SECONDS,
                anthropic_version=self.anthropic_version,
            ) as client:
                stream = await client.messages.create(**request_params)
                try:
                    async for event in stream:
                        if job_id not in active_llm_jobs:
                            logger.debug(f"Streaming stopped: job {job_id} no longer active")
                            break
                        try:
                            chunk = event.model_dump(mode="json")
                        except Exception as chunk_exc:
                            log_exception(logger, chunk_exc, "Failed to parse Anthropic stream event")
                            continue

                        event_type = chunk.get("type")
                        if event_type == "content_block_delta":
                            delta = chunk.get("delta")
                            if not isinstance(delta, dict) or delta.get("type") != "text_delta":
                                continue
                            text = delta.get("text", "")
                            if not isinstance(text, str):
                                continue
                            buffer_output += text
                            if not llm_request.is_json_output:
                                chunk_response.output = text
                                yield chunk_response.model_dump_json() + "\n"
                        elif event_type == "message_start":
                            usage = (chunk.get("message") or {}).get("usage") or {}
                            response_data = _merge_stream_usage(response_data, usage)
                        elif event_type == "message_delta":
                            usage = chunk.get("usage") or {}
                            delta = chunk.get("delta") or {}
                            response_data = _merge_stream_usage(response_data, usage)
                            response_data["stop_reason"] = delta.get("stop_reason", "failed")
                        elif event_type == "message_stop":
                            try:
                                final_output = (
                                    extract_json_from_llm_response(buffer_output)
                                    if llm_request.is_json_output
                                    else buffer_output
                                )
                            except Exception as transform_err:
                                logger.error("Post-processing failed | job_id=%s", job_id, exc_info=transform_err)
                                final_output = buffer_output
                            try:
                                final_llm_response = self._create_final_llm_response(
                                    llm_request,
                                    default_llm_response_obj,
                                    start_time,
                                    final_output,
                                    user.access_token,
                                    response_data,
                                    user.space_id,
                                )
                                yield final_llm_response.model_dump_json() + "\n"
                            except Exception as final_err:
                                logger.error("Final response creation failed | job_id=%s", job_id, exc_info=final_err)
                                yield f"Failed to finalize response: {str(final_err)}"
                            break
                finally:
                    await stream.close()
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, "Anthropic provider stream error")
            default_llm_response_obj.status = "failed"
            default_llm_response_obj.finish_reason = "error"
            default_llm_response_obj.error = readable_error(e, self.api_key)
            default_llm_response_obj.created_on = datetime.now(timezone.utc)
            default_llm_response_obj.time_taken = round(time.perf_counter() - start_time, 2)
            yield default_llm_response_obj.model_dump_json() + "\n"

    def _create_request_params(self, llm_request: LLMRequest) -> dict:
        if isinstance(llm_request.input, str):
            messages = [{"role": "user", "content": llm_request.input}]
        elif isinstance(llm_request.input, list):
            messages = []
            for msg in llm_request.input:
                if hasattr(msg, "role") and hasattr(msg, "content"):
                    role = "user" if msg.role == "user" else "assistant"
                    messages.append({"role": role, "content": msg.content})
        else:
            raise ValueError("Invalid input format. Must be string or list of messages.")

        model_raw = llm_request.model or ""
        model_name, separator, max_suffix = model_raw.rpartition("/")
        if not separator:
            model_name, max_suffix = model_raw, ""
        max_tokens_from_model = int(max_suffix) if max_suffix.isdigit() else None

        request_params = {
            "model": model_name,
            "messages": messages,
        }
        if llm_request.max_output_tokens and llm_request.max_output_tokens > 0:
            request_params["max_tokens"] = llm_request.max_output_tokens
        elif max_tokens_from_model is not None:
            request_params["max_tokens"] = max_tokens_from_model
        else:
            request_params["max_tokens"] = anthropic.omit

        if llm_request.json_schema:
            schema_str = json.dumps(llm_request.json_schema, indent=2)
            for msg in reversed(messages):
                if msg["role"] == "user":
                    msg["content"] += f"""
                        Return ONLY valid JSON matching this schema:
                        {schema_str}

                        Do not include any extra text.
                        """
                    break

        if llm_request.files:
            user_message_index = None
            for idx in range(len(messages) - 1, -1, -1):
                if messages[idx].get("role") == "user":
                    user_message_index = idx
                    break
            if user_message_index is None:
                messages.append({"role": "user", "content": []})
                user_message_index = len(messages) - 1
            user_content = messages[user_message_index].get("content")
            if isinstance(user_content, str):
                messages[user_message_index]["content"] = [{"type": "text", "text": user_content}]
            elif not isinstance(user_content, list):
                messages[user_message_index]["content"] = []
            for file_data in llm_request.files:
                base64_uri = file_to_base64(file_data)
                if not base64_uri:
                    continue
                mime_type, encoded_content = split_data_uri(base64_uri)
                file_type = "image" if mime_type.startswith("image/") else "document"
                messages[user_message_index]["content"].append(
                    {
                        "type": file_type,
                        "source": {
                            "type": "base64",
                            "media_type": mime_type,
                            "data": encoded_content,
                        },
                    }
                )

        return request_params

    @staticmethod
    def _normalize_response_data(response_data: dict) -> dict:
        usage = response_data.get("usage") or {}
        return {
            **response_data,
            "usage": {
                "input_tokens": usage.get("input_tokens") or 0,
                "output_tokens": usage.get("output_tokens") or 0,
                "cache_read_input_tokens": usage.get("cache_read_input_tokens") or 0,
                "cache_creation_input_tokens": usage.get("cache_creation_input_tokens") or 0,
                "reasoning_tokens": usage.get("reasoning_tokens") or 0,
            },
        }

    def _extract_output_text_from_response(self, response_data: dict) -> str:
        content_array = response_data.get("content", [])
        for content_item in content_array:
            if content_item.get("type") == "text":
                return content_item.get("text", "")
        logger.warning("Could not find output_text in Anthropic response structure")
        return ""

    def _create_initial_llm_response_with_defaults(self, llm_request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
            status=None,
            finish_reason=None,
            stream=llm_request.stream,
            max_output_tokens=llm_request.max_output_tokens,
            is_json_output=llm_request.is_json_output,
            credential_name=llm_request.credential_name,
            error=None,
        )

    def _create_final_llm_response(
        self,
        llm_request: LLMRequest,
        default_llm_response_obj: LLMResponse,
        start_time: float,
        output: str,
        jwt: str,
        response_data,
        space_id: str = None,
    ) -> LLMResponse:
        llm_response = default_llm_response_obj
        end_time = time.perf_counter()
        usage = response_data.get("usage", {})
        llm_response.output = output
        llm_response.finish_reason = response_data.get("stop_reason", None)
        llm_response.status = self._map_anthropic_finish_reason_to_status(
            response_data.get("stop_reason", "failed")
        )
        llm_response.created_on = datetime.now(timezone.utc)
        llm_response.time_taken = round(end_time - start_time, 2)
        llm_response.input_tokens = usage.get("input_tokens", 0)
        llm_response.input_cached_tokens = usage.get("cache_read_input_tokens", 0)
        llm_response.cache_write_tokens = usage.get("cache_creation_input_tokens", 0)
        llm_response.output_tokens = usage.get("output_tokens", 0)
        llm_response.output_reasoning_tokens = usage.get("reasoning_tokens", 0)

        if not is_byok(llm_request.credential_name):
            if agent_has_fixed_credits(llm_request.ref_id, jwt):
                logger.debug(f"Skipping platform credit usage for agent {llm_request.ref_id} (fixed credits).")
                return llm_response

            credit_usage_data = self._build_anthropic_credit_usage(llm_request, llm_response, space_id)
            if not credit_usage_data:
                logger.debug(f"No credit usage to post for request ID {llm_request.ref_id}.")
                return llm_response

            credit_manager = CreditManagerService()
            try:
                credit_manager.post_credit_usage(task="anthropic", request=credit_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted credit usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post credit usage data for request ID {llm_request.ref_id}. Error: {str(e)}")
                raise HTTPException(status_code=500, detail=f"Failed to post credit usage: {str(e)}")
        else:
            try:
                byok_usage_data = self._build_anthropic_byok_usage(llm_request, llm_response, space_id, jwt)
                if not byok_usage_data:
                    logger.debug(f"No BYOK usage to post for request ID {llm_request.ref_id}.")
                    return llm_response

                byok_manager = ByokUsageManager()
                byok_manager.post_byok_usage(task="anthropic", request=byok_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted BYOK usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post BYOK usage data for request ID {llm_request.ref_id}. Error: {str(e)}")

        return llm_response

    def _map_anthropic_finish_reason_to_status(self, stop_reason: str) -> str:
        mapping = {
            "end_turn": "completed",
            "max_tokens": "incomplete",
            "stop_sequence": "completed",
            "tool_use": "tool_calls",
            "pause_turn": "paused",
            "refusal": "content_filter",
        }
        return mapping.get(stop_reason, "failed")

    def _build_anthropic_credit_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None):
        input_tokens = max(llm_response.input_tokens or 0, 0)
        output_tokens = max(llm_response.output_tokens or 0, 0)
        cache_read_tokens = max(llm_response.input_cached_tokens or 0, 0)
        cache_write_tokens = max(llm_response.cache_write_tokens or 0, 0)

        def build_entry(service_type: str, tokens: int) -> dict:
            return {
                "ServiceType": service_type,
                "ConsumedUnit": tokens,
                "RefType": llm_request.ref_type,
                "RefId": llm_request.ref_id,
                "RefName": llm_request.ref_name,
                "Action": llm_request.action,
                "TriggeredByAgent": llm_request.ref_name,
                "SpaceId": space_id,
            }

        credit_usage_data = []
        if input_tokens > 0:
            credit_usage_data.append(build_entry("CustomInputService", input_tokens))
        if output_tokens > 0:
            credit_usage_data.append(build_entry("CustomOutputService", output_tokens))
        if cache_read_tokens > 0:
            credit_usage_data.append(build_entry("CustomCacheReadService", cache_read_tokens))
        if cache_write_tokens > 0:
            credit_usage_data.append(build_entry("CustomCacheWriteService", cache_write_tokens))
        return credit_usage_data

    def _build_anthropic_byok_usage(
        self,
        llm_request: LLMRequest,
        llm_response: LLMResponse,
        space_id: str = None,
        jwt: str = None,
    ):
        input_tokens = max(llm_response.input_tokens or 0, 0)
        output_tokens = max(llm_response.output_tokens or 0, 0)
        cache_read_tokens = max(llm_response.input_cached_tokens or 0, 0)
        cache_write_tokens = max(llm_response.cache_write_tokens or 0, 0)
        credential_name = resolve_credential_name(
            llm_request.credential_name,
            jwt=jwt,
            provider=llm_request.provider,
            model=llm_request.model,
            capability="text",
        )

        def build_entry(service_type, tokens):
            return {
                "ServiceType": service_type,
                "Provider": llm_request.provider,
                "Model": llm_request.model,
                "ConsumedUnit": tokens,
                "UnitType": "Tokens",
                "CredentialName": credential_name,
                "RefType": llm_request.ref_type,
                "RefId": llm_request.ref_id,
                "RefName": llm_request.ref_name,
                "Action": llm_request.action,
                "TriggeredByAgent": llm_request.ref_name,
                "SpaceId": space_id,
            }

        entries = []
        if input_tokens > 0:
            entries.append(build_entry("CustomInputService", input_tokens))
        if output_tokens > 0:
            entries.append(build_entry("CustomOutputService", output_tokens))
        if cache_read_tokens > 0:
            entries.append(build_entry("CustomCacheReadService", cache_read_tokens))
        if cache_write_tokens > 0:
            entries.append(build_entry("CustomCacheWriteService", cache_write_tokens))
        return entries
