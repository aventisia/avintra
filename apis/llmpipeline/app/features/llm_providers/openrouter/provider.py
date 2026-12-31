# OpenRouter LLM provider: the legacy route, served by the official OpenAI library's chat and embedding APIs.
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone

from fastapi import HTTPException

from app.core.byok_usage_manager import ByokUsageManager
from app.core.config import settings
from app.core.credit_manager import CreditManagerService
from app.core.logger import log_exception, logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credit_utils import agent_has_fixed_credits
from app.features.litellm.core.credentials import is_byok
from app.features.litellm.core.provider_registry import normalize_openrouter_model_id
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.features.llm_providers.llm_providers_schemas import (
    EmbeddingRequest,
    EmbeddingResponse,
    LLMChunkResponse,
    LLMRequest,
    LLMResponse,
)
from app.features.llm_providers.llm_providers_utils import (
    _file_input_filename,
    extract_json_from_llm_response,
)
from app.utils.file_converter_utils import file_to_base64

from app.features.llm_providers.llm_providers_base import BaseLLMProvider
from app.features.llm_providers.openrouter.sdk import (
    EMBEDDING_TIMEOUT_SECONDS,
    GENERATION_TIMEOUT_SECONDS,
    build_client,
    raise_if_failed,
    readable_error,
    response_dict,
)

_OPENROUTER_MODEL_MAP = {
    "claude-4.5-sonnet": {
        "input": "Claude45SonnetInput",
        "output": "Claude45SonnetOutput",
        "cache": "Claude45SonnetCached",
    },
    "claude-4.5-haiku": {
        "input": "Claude45HaikuInput",
        "output": "Claude45HaikuOutput",
        "cache": "Claude45HaikuCached",
    },
    "grok-3-mini": {
        "input": "Grok3MiniInput",
        "output": "Grok3MiniOutput",
        "cache": "Grok3MiniCached",
    },
    "qwen3-vl-32b-instruct": {
        "input": "Qwen3Vl32bInstructInput",
        "output": "Qwen3Vl32bInstructOutput",
        "cache": "Qwen3Vl32bInstructCached",
    },
}

_EMBEDDING_MODEL_MAP = {
    "openai/text-embedding-3-small": "OpenRouterOpenAIEmbedding3Small",
    "openai/text-embedding-ada-002": "OpenRouterOpenAIEmbeddingAda002",
}

_OPENROUTER_ROLE_MAP = {
    "user": "user",
    "system": "system",
    "developer": "system",
    "assistant": "assistant",
    "model": "assistant",
}


def _model_service_map(model: str | None) -> dict:
    model_name = (model or "").strip().lower().split("/")[-1]
    service_map = _OPENROUTER_MODEL_MAP.get(model_name)
    if not service_map:
        for key, value in _OPENROUTER_MODEL_MAP.items():
            if model_name.startswith(key):
                service_map = value
                break
    if not service_map:
        normalized = "".join(part.capitalize() for part in model_name.split("-"))
        service_map = {
            "input": f"{normalized}Input",
            "output": f"{normalized}Output",
            "cache": f"{normalized}Cached",
        }
    return service_map


def _embedding_service_type(model: str | None) -> str | None:
    raw_model = normalize_openrouter_model_id(model or "").lower()
    short_model = raw_model.split("/")[-1] if "/" in raw_model else raw_model
    return _EMBEDDING_MODEL_MAP.get(raw_model) or _EMBEDDING_MODEL_MAP.get(short_model)


class OpenRouterProvider(BaseLLMProvider):
    """OpenRouter provider for legacy text and embedding routes."""

    def __init__(
        self,
        api_url: str = settings.OPENROUTER_API_URL,
        api_key: str = settings.OPENROUTER_API_KEY,
    ):
        self._default_api_url = api_url.rstrip("/")
        self._default_api_key = api_key
        self.api_url = self._default_api_url
        self.api_key = self._default_api_key
        self._byok_credential_name: str | None = None

    def _apply_byok_credential(self, credential_data: dict) -> None:
        api_key = credential_data.get("ApiKey")
        if not api_key:
            raise HTTPException(status_code=400, detail="Invalid BYOK credentials")
        api_url = credential_data.get("Url") or credential_data.get("Host") or self._default_api_url
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key

    async def _handle_byok_and_credits(
        self,
        credential_name: str | None,
        user: User,
        *,
        provider: str,
        model: str,
        capability: str,
    ) -> None:
        if is_byok(credential_name):
            vault_credential = VaultCredentialManager()
            # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it off the event loop.
            credential = await asyncio.to_thread(
                vault_credential.get_vault_credential_secret_by_name,
                credential_name,
                user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
                provider=provider,
                model=model,
                capability=capability,
            )

            if not credential:
                raise HTTPException(status_code=400, detail="Invalid BYOK credentials")

            credential_data = credential.get("data") or credential
            self._byok_credential_name = (
                credential.get("Name") or credential_data.get("Name") or str(credential_name).strip()
            )
            self._apply_byok_credential(credential_data)
        else:
            self.api_url = self._default_api_url
            self.api_key = self._default_api_key
            self._byok_credential_name = None
            credit_mgr = CreditManagerService()
            if not await asyncio.to_thread(
                credit_mgr.has_sufficient_credits, "openrouter", user.access_token
            ):
                raise HTTPException(status_code=400, detail="Insufficient credits")

    async def generate_llm_response(self, llm_request: LLMRequest, user: User):
        logger.debug(f"[NO STREAMING] Prompt sent to OpenRouter with model: {llm_request.model}")

        await self._handle_byok_and_credits(
            llm_request.credential_name,
            user,
            provider=llm_request.provider,
            model=llm_request.model,
            capability="text",
        )

        response_data = {}
        default_response = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()
        request_kwargs = self._request_kwargs(llm_request, stream_value=llm_request.stream)

        try:
            async with build_client(self.api_key, self.api_url, GENERATION_TIMEOUT_SECONDS) as client:
                response = await client.chat.completions.create(**request_kwargs)
                response_data = response_dict(response)

                logger.debug("OpenRouter response data:\n%s", json.dumps(response_data, indent=2))
                raise_if_failed(response_data)

                content = self._response_content(response_data)
                output = extract_json_from_llm_response(content) if llm_request.is_json_output else content
                return self._create_final_llm_response(
                    llm_request,
                    default_response,
                    start_time,
                    output,
                    user.access_token,
                    response_data,
                    user.space_id,
                )
        except Exception as e:
            error_context = response_data.get("error", "") if isinstance(response_data, dict) else ""
            log_exception(logger, e, "OpenRouter llm transactional request error: ", error_context)

            default_response.status = "failed"
            default_response.finish_reason = "error"
            default_response.error = readable_error(e, self.api_key)
            default_response.created_on = datetime.now(timezone.utc)
            default_response.time_taken = round(time.perf_counter() - start_time, 2)
            return default_response

    async def stream_llm_response(self, llm_request: LLMRequest, job_id: str, user: User):
        logger.debug(f"[STREAMING] Prompt sent to OpenRouter with model: {llm_request.model}")

        await self._handle_byok_and_credits(
            llm_request.credential_name,
            user,
            provider=llm_request.provider,
            model=llm_request.model,
            capability="text",
        )

        chunk_response = LLMChunkResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
        )
        buffer_output = ""
        default_response = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()
        request_kwargs = self._request_kwargs(llm_request, stream_value=True)
        usage_data: dict = {}
        finish_reason = None

        try:
            async with build_client(self.api_key, self.api_url, GENERATION_TIMEOUT_SECONDS) as client:
                stream = await client.chat.completions.create(**request_kwargs)
                try:
                    async for chunk_obj in stream:
                        if job_id not in active_llm_jobs:
                            break

                        chunk = response_dict(chunk_obj) if not isinstance(chunk_obj, dict) else chunk_obj

                        if chunk.get("usage"):
                            usage_data = chunk["usage"]

                        # IMPORTANT NOTE: OpenRouter sends a trailing usage-only chunk with no
                        # `choices` once `stream_options.include_usage` is set, so it must be
                        # captured above and skipped here.
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue

                        choice = choices[0] if isinstance(choices[0], dict) else {}
                        finish_reason = choice.get("finish_reason") or finish_reason
                        delta = (choice.get("delta") or {}).get("content") if isinstance(choice.get("delta"), dict) else None
                        if not delta:
                            continue

                        buffer_output += delta
                        chunk_response.output = delta
                        yield chunk_response.model_dump_json() + "\n"
                finally:
                    await stream.close()

                final_output = json.loads(buffer_output) if llm_request.is_json_output else buffer_output
                usage_response = {
                    "usage": usage_data,
                    "choices": [{"finish_reason": finish_reason}],
                    "created": int(time.time()),
                }
                final_response = self._create_final_llm_response(
                    llm_request,
                    default_response,
                    start_time,
                    final_output,
                    user.access_token,
                    usage_response,
                    user.space_id,
                )
                yield final_response.model_dump_json() + "\n"
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, "OpenRouter streaming failed")

            default_response.status = "failed"
            default_response.finish_reason = "error"
            default_response.error = readable_error(e, self.api_key)
            default_response.created_on = datetime.now(timezone.utc)
            default_response.time_taken = round(time.perf_counter() - start_time, 2)
            yield default_response.model_dump_json() + "\n"

    @staticmethod
    def _response_content(response_data: dict):
        choices = response_data.get("choices") or []
        choice = choices[0] if choices and isinstance(choices[0], dict) else {}
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        return message.get("content", "")

    def _messages(self, llm_request: LLMRequest) -> list[dict]:
        messages = []
        if isinstance(llm_request.input, str):
            messages.append({"role": "user", "content": llm_request.input})
        elif isinstance(llm_request.input, list):
            for msg in llm_request.input:
                if hasattr(msg, "role") and hasattr(msg, "content"):
                    role = _OPENROUTER_ROLE_MAP.get(msg.role, "user")
                    messages.append({"role": role, "content": msg.content})
        else:
            raise ValueError("Input must be a string or a list of messages.")

        if llm_request.files:
            user_message_index = None
            for idx in range(len(messages) - 1, -1, -1):
                if messages[idx]["role"] == "user":
                    user_message_index = idx
                    break

            if user_message_index is None:
                messages.append({"role": "user", "content": []})
                user_message_index = len(messages) - 1

            content = messages[user_message_index].get("content")
            if isinstance(content, str):
                messages[user_message_index]["content"] = [{"type": "text", "text": content}]
            elif content is None:
                messages[user_message_index]["content"] = []

            for file_data in llm_request.files:
                data_uri = file_to_base64(file_data)
                if not data_uri:
                    continue

                filename = _file_input_filename(file_data, default="file")
                mime_type = "application/octet-stream"
                if data_uri.startswith("data:"):
                    mime_type = data_uri.split(";")[0][5:]

                if mime_type.startswith("image/"):
                    messages[user_message_index]["content"].append(
                        {"type": "image_url", "image_url": {"url": data_uri}}
                    )
                elif mime_type.startswith("audio/"):
                    audio_format = mime_type.split("/")[-1]
                    base64_data = data_uri.split(",", 1)[1]
                    messages[user_message_index]["content"].append(
                        {
                            "type": "input_audio",
                            "input_audio": {"data": base64_data, "format": audio_format},
                        }
                    )
                else:
                    messages[user_message_index]["content"].append(
                        {
                            "type": "file",
                            "file": {"filename": filename, "file_data": data_uri},
                        }
                    )
        return messages

    def _request_kwargs(self, llm_request: LLMRequest, *, stream_value) -> dict:
        response_format = None
        output_type = None
        if llm_request.json_schema:
            response_format = {"type": "json_object", "json_schema": llm_request.json_schema}
        elif llm_request.is_json_output:
            response_format = {"type": "json_object"}
        else:
            output_type = "text"

        kwargs: dict = {
            "model": normalize_openrouter_model_id(llm_request.model),
            "messages": self._messages(llm_request),
            "stream": stream_value,
            "response_format": response_format,
        }
        if llm_request.max_output_tokens:
            kwargs["max_tokens"] = llm_request.max_output_tokens
        if output_type:
            kwargs["extra_body"] = {"output_type": output_type}
        if stream_value:
            kwargs["stream_options"] = {"include_usage": True}
        return kwargs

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
        output,
        jwt: str,
        response_data,
        space_id: str = None,
    ) -> LLMResponse:
        llm_response = default_llm_response_obj
        end_time = time.perf_counter()
        usage = response_data.get("usage") or {}
        prompt_details = usage.get("prompt_tokens_details") or {}
        completion_details = usage.get("completion_tokens_details") or {}
        choices = response_data.get("choices") or []
        choice = choices[0] if choices and isinstance(choices[0], dict) else {}

        llm_response.output = output
        llm_response.status = "success"
        llm_response.finish_reason = choice.get("finish_reason", None)
        created = response_data.get("created", 0)
        llm_response.created_on = datetime.fromtimestamp(
            created if isinstance(created, (int, float)) else 0, tz=timezone.utc
        )
        llm_response.time_taken = round(end_time - start_time, 2)
        llm_response.input_tokens = usage.get("prompt_tokens", 0) or 0
        llm_response.input_cached_tokens = prompt_details.get("cached_tokens", 0) or 0
        llm_response.output_tokens = usage.get("completion_tokens", 0) or 0
        llm_response.output_reasoning_tokens = completion_details.get("reasoning_tokens", 0) or 0

        if not is_byok(llm_request.credential_name):
            if agent_has_fixed_credits(llm_request.ref_id, jwt):
                logger.debug(f"Skipping platform credit usage for agent {llm_request.ref_id} (fixed credits).")
                return llm_response

            credit_usage_data = self._build_openrouter_credit_usage(llm_request, llm_response, space_id)
            if not credit_usage_data:
                logger.debug(f"No credit usage to post for request ID {llm_request.ref_id}.")
                return llm_response

            credit_manager = CreditManagerService()
            try:
                credit_manager.post_credit_usage(task="openrouter", request=credit_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted credit usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post credit usage data for request ID {llm_request.ref_id}. Error: {str(e)}")
                raise HTTPException(status_code=500, detail=f"Failed to post credit usage: {str(e)}")
        else:
            try:
                byok_usage_data = self._build_openrouter_byok_usage(llm_request, llm_response, space_id)
                byok_manager = ByokUsageManager()
                byok_manager.post_byok_usage(task="openrouter", request=byok_usage_data, jwt=jwt)
                logger.debug(f"Successfully posted BYOK usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post BYOK usage data for request ID {llm_request.ref_id}. Error: {str(e)}")

        return llm_response

    def _build_openrouter_credit_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None):
        service_map = _model_service_map(llm_request.model)
        input_tokens = max(getattr(llm_response, "input_tokens", 0) or 0, 0)
        output_tokens = max(getattr(llm_response, "output_tokens", 0) or 0, 0)
        cached_tokens = max(getattr(llm_response, "input_cached_tokens", 0) or 0, 0)

        def build_entry(service_type, tokens):
            return {
                "ServiceType": service_type,
                "ConsumedUnit": tokens,
                "RefType": llm_request.ref_type,
                "RefId": llm_request.ref_id,
                "RefName": llm_request.ref_name,
                "Action": llm_request.action,
                "TriggeredByAgent": llm_request.ref_name,
            }

        credit_usage = []
        if input_tokens > 0:
            credit_usage.append(build_entry(service_map["input"], input_tokens))
        if cached_tokens > 0:
            credit_usage.append(build_entry(service_map["cache"], cached_tokens))
        if output_tokens > 0:
            credit_usage.append(build_entry(service_map["output"], output_tokens))
        logger.debug("Credit usage: %s", json.dumps(credit_usage, default=str))
        return credit_usage

    def _build_openrouter_byok_usage(
        self,
        llm_request: LLMRequest,
        llm_response: LLMResponse,
        space_id: str = None,
    ):
        service_map = _model_service_map(llm_request.model)
        input_tokens = max(getattr(llm_response, "input_tokens", 0) or 0, 0)
        output_tokens = max(getattr(llm_response, "output_tokens", 0) or 0, 0)
        cached_tokens = max(getattr(llm_response, "input_cached_tokens", 0) or 0, 0)

        credential_name = self._byok_credential_name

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

        byok_usage = []
        if input_tokens > 0:
            byok_usage.append(build_entry(service_map["input"], input_tokens))
        if cached_tokens > 0:
            byok_usage.append(build_entry(service_map["cache"], cached_tokens))
        if output_tokens > 0:
            byok_usage.append(build_entry(service_map["output"], output_tokens))
        return byok_usage

    async def generate_embeddings(self, embedding_request: EmbeddingRequest, user: User):
        logger.debug(f"[EMBEDDING] Request sent to OpenRouter with model: {embedding_request.model}")

        await self._handle_byok_and_credits(
            embedding_request.credential_name,
            user,
            provider=embedding_request.provider,
            model=embedding_request.model,
            capability="embedding",
        )

        response_data = {}
        start_time = time.perf_counter()
        payload = {
            "model": normalize_openrouter_model_id(embedding_request.model),
            "input": embedding_request.input,
            "encoding_format": embedding_request.encoding_format,
        }
        if embedding_request.dimensions:
            payload["dimensions"] = embedding_request.dimensions

        try:
            async with build_client(self.api_key, self.api_url, EMBEDDING_TIMEOUT_SECONDS) as client:
                response = await client.embeddings.create(**payload)
                response_data = response_dict(response)

                embeddings = [item["embedding"] for item in response_data.get("data", [])]
                end_time = time.perf_counter()
                embedding_response = EmbeddingResponse(
                    provider=embedding_request.provider,
                    model=embedding_request.model,
                    embeddings=embeddings,
                    created_on=datetime.now(timezone.utc),
                    time_taken=round(end_time - start_time, 2),
                    input_tokens=(response_data.get("usage") or {}).get("total_tokens") or 0,
                    credential_name=embedding_request.credential_name,
                    status="completed",
                )

                if not is_byok(embedding_request.credential_name):
                    credit_usage = self._build_openrouter_embedding_credit_usage(
                        embedding_request, embedding_response, user.space_id
                    )
                    credit_manager = CreditManagerService()
                    try:
                        credit_manager.post_credit_usage(
                            task="openrouter",
                            request=credit_usage,
                            jwt=user.access_token,
                        )
                        logger.debug("Embedding credit usage posted successfully.")
                    except Exception as e:
                        logger.error(f"Failed to post embedding credit usage: {str(e)}")
                        raise HTTPException(status_code=500, detail="Credit usage failed")
                else:
                    byok_usage = self._build_openrouter_embedding_byok_usage(
                        embedding_request,
                        embedding_response,
                        user.space_id,
                    )
                    byok_manager = ByokUsageManager()
                    try:
                        if byok_usage:
                            byok_manager.post_byok_usage(
                                task="openrouter",
                                request=byok_usage,
                                jwt=user.access_token,
                            )
                        logger.debug("Embedding BYOK usage posted successfully.")
                    except Exception as e:
                        logger.error(f"Failed to post embedding BYOK usage: {str(e)}")

                return embedding_response
        except Exception as e:
            error_context = response_data.get("error", "") if isinstance(response_data, dict) else ""
            log_exception(logger, e, "OpenRouter embedding error", error_context)
            return EmbeddingResponse(
                provider=embedding_request.provider,
                model=embedding_request.model,
                embeddings=[],
                status="failed",
                error=readable_error(e, self.api_key),
            )

    def _build_openrouter_embedding_credit_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
    ):
        input_tokens = max(embedding_response.input_tokens or 0, 0)
        return [
            {
                "ServiceType": _embedding_service_type(embedding_request.model),
                "ConsumedUnit": input_tokens,
                "RefType": embedding_request.reference_type,
                "RefId": embedding_request.reference_id,
                "RefName": embedding_request.reference_name,
                "Action": embedding_request.action,
                "TriggeredByAgent": None,
                "SpaceId": space_id,
            }
        ]

    def _build_openrouter_embedding_byok_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
    ):
        input_tokens = max(embedding_response.input_tokens or 0, 0)
        service_type = _embedding_service_type(embedding_request.model)
        if not service_type or input_tokens <= 0:
            logger.warning(f"No embedding BYOK usage recorded for model {embedding_request.model}.")
            return []

        credential_name = self._byok_credential_name
        return [
            {
                "ServiceType": service_type,
                "Provider": embedding_request.provider,
                "Model": embedding_request.model,
                "ConsumedUnit": input_tokens,
                "UnitType": "Tokens",
                "CredentialName": credential_name,
                "RefType": embedding_request.reference_type,
                "RefId": embedding_request.reference_id,
                "RefName": embedding_request.reference_name,
                "Action": embedding_request.action,
                "TriggeredByAgent": None,
                "SpaceId": space_id,
            }
        ]
