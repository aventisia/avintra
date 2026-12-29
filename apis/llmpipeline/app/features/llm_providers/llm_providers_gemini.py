# Gemini LLM provider served by the official google-genai library.
from __future__ import annotations

import json
import time
from contextlib import aclosing
from datetime import datetime, timezone

from fastapi import HTTPException
from google.genai import types

from app.core.byok_usage_manager import ByokUsageManager
from app.core.config import settings
from app.core.credit_manager import CreditManagerService
from app.core.logger import log_exception, logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credit_utils import agent_has_fixed_credits
from app.features.litellm.core.credentials import is_byok, resolve_credential_name
from app.features.llm_providers.gemini_sdk import (
    EMBEDDING_TIMEOUT_SECONDS,
    GENERATION_TIMEOUT_SECONDS,
    GeminiUsage,
    blocked_prompt_message,
    build_client,
    close_client,
    embedding_contents,
    embedding_vectors,
    finish_reason_of,
    inline_data_part,
    readable_error,
    response_text,
    sanitize_response_schema,
    usage_from_response,
    validate_byok_credentials,
)
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.features.llm_providers.llm_providers_schemas import (
    EmbeddingRequest,
    EmbeddingResponse,
    LLMChunkResponse,
    LLMRequest,
    LLMResponse,
)
from app.features.llm_providers.llm_providers_utils import extract_json_from_llm_response
from app.utils.errors import one_line, redact_secrets
from app.utils.file_converter_utils import file_to_base64

from .llm_providers_base import BaseLLMProvider


class GeminiProvider(BaseLLMProvider):
    """
    Gemini LLM provider implementation.
    Supports streaming, non-streaming, BYOK, and credit enforcement.
    """

    def __init__(
        self,
        api_url: str = settings.GEMINI_API_URL,
        api_key: str = settings.GEMINI_API_KEY,
    ):
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key

    async def generate_llm_response(self, llm_request: LLMRequest, user: User):
        logger.info(f"[NO STREAMING] Prompt sent to Gemini with model: {llm_request.model}")

        api_key, api_url = self._handle_byok_and_credits(llm_request, user)
        default_response = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()
        try:
            contents, config = self._create_contents_and_config(llm_request)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, "GoogleGemini llm request build error: ")
            return self._failed_response(default_response, start_time, readable_error(e, api_key))

        try:
            client = build_client(api_key, api_url, GENERATION_TIMEOUT_SECONDS)
            try:
                response = await client.aio.models.generate_content(
                    model=llm_request.model,
                    contents=contents,
                    config=config,
                )
            finally:
                await close_client(client)

            if not (getattr(response, "candidates", None) or []):
                message = blocked_prompt_message(response) or "Gemini returned no response."
                return self._failed_response(
                    default_response,
                    start_time,
                    one_line(redact_secrets(message, api_key)),
                )

            output = response_text(response)
            if llm_request.is_json_output:
                output = extract_json_from_llm_response(output)

            usage = usage_from_response(response) or GeminiUsage()
            return self._create_final_llm_response(
                llm_request,
                default_response,
                start_time,
                output,
                user.access_token,
                usage,
                finish_reason_of(response),
                user.space_id,
            )
        except Exception as e:
            log_exception(logger, e, "GoogleGemini llm transactional request error: ")
            return self._failed_response(default_response, start_time, readable_error(e, api_key))

    async def stream_llm_response(self, llm_request: LLMRequest, job_id: str, user: User):
        logger.info(f"[STREAMING] Prompt sent to Gemini with model: {llm_request.model}")

        api_key, api_url = self._handle_byok_and_credits(llm_request, user)
        chunk_response = LLMChunkResponse(
            provider=llm_request.provider,
            model=llm_request.model,
            output="",
        )
        buffer_output = ""
        default_response = self._create_initial_llm_response_with_defaults(llm_request)
        start_time = time.perf_counter()
        try:
            contents, config = self._create_contents_and_config(llm_request)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, "GoogleGemini stream request build error: ")
            yield self._failed_response(default_response, start_time, readable_error(e, api_key)).model_dump_json() + "\n"
            return

        usage = GeminiUsage()
        finish_reason = ""
        blocked_message = None
        cancelled = False
        final_response = None
        failed_response = None

        try:
            client = build_client(api_key, api_url, GENERATION_TIMEOUT_SECONDS)
            try:
                stream = await client.aio.models.generate_content_stream(
                    model=llm_request.model,
                    contents=contents,
                    config=config,
                )
                async with aclosing(stream):
                    async for chunk in stream:
                        if job_id not in active_llm_jobs:
                            logger.info(f"Job {job_id} cancelled. Stopping Gemini stream.")
                            cancelled = True
                            break

                        chunk_usage = usage_from_response(chunk)
                        if chunk_usage is not None:
                            usage = chunk_usage
                        if not (getattr(chunk, "candidates", None) or []):
                            block = blocked_prompt_message(chunk)
                            if block:
                                blocked_message = block
                        reason = finish_reason_of(chunk)
                        if reason:
                            finish_reason = reason
                        delta = response_text(chunk)
                        if not delta:
                            continue
                        buffer_output += delta
                        chunk_response.output = delta
                        yield chunk_response.model_dump_json() + "\n"

                if not finish_reason and blocked_message:
                    failed_response = self._failed_response(
                        default_response,
                        start_time,
                        one_line(redact_secrets(blocked_message, api_key)),
                    )
                else:
                    final_output = buffer_output
                    if llm_request.is_json_output:
                        try:
                            final_output = extract_json_from_llm_response(buffer_output)
                        except Exception:
                            final_output = buffer_output
                    final_response = self._create_final_llm_response(
                        llm_request,
                        default_response,
                        start_time,
                        final_output,
                        user.access_token,
                        usage,
                        finish_reason,
                        user.space_id,
                    )
            finally:
                await close_client(client)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, "Gemini streaming failed")
            failed_response = self._failed_response(default_response, start_time, readable_error(e, api_key))

        if cancelled:
            return
        if failed_response is not None:
            yield failed_response.model_dump_json() + "\n"
        elif final_response is not None:
            yield final_response.model_dump_json() + "\n"

    def _create_contents_and_config(self, llm_request: LLMRequest):
        contents: list[types.Content] = []
        system_parts: list[str] = []

        if isinstance(llm_request.input, str):
            contents.append(
                types.Content(role="user", parts=[types.Part.from_text(text=llm_request.input)])
            )
        elif isinstance(llm_request.input, list):
            for msg in llm_request.input:
                if not (hasattr(msg, "role") and hasattr(msg, "content")):
                    continue
                role = msg.role.lower()
                if role in ("system", "developer"):
                    if msg.content:
                        system_parts.append(msg.content)
                    continue
                gemini_role = "model" if role in ("assistant", "model") else "user"
                contents.append(
                    types.Content(role=gemini_role, parts=[types.Part.from_text(text=msg.content)])
                )
        else:
            raise ValueError("Input must be a string or a list of messages.")

        if llm_request.files:
            for file_data in llm_request.files:
                base64_uri = file_to_base64(file_data)
                if not base64_uri:
                    continue
                part = inline_data_part(base64_uri)
                if part is None:
                    continue
                target_role = (
                    contents[-1].role
                    if contents and contents[-1].role in ("user", "model")
                    else "user"
                )
                contents.append(types.Content(role=target_role, parts=[part]))

        config_kwargs: dict = {
            "response_mime_type": "text/plain",
            # IMPORTANT NOTE: the SDK follows continuation tokens in extra billed calls by default; prior code made one call.
            "automatic_continuation": False,
        }
        if llm_request.max_output_tokens:
            config_kwargs["max_output_tokens"] = llm_request.max_output_tokens

        if llm_request.json_schema:
            schema = llm_request.json_schema
            if isinstance(schema, str):
                try:
                    schema = json.loads(schema)
                except json.JSONDecodeError:
                    pass
            dropped: set[str] = set()
            config_kwargs["response_schema"] = sanitize_response_schema(schema, dropped)
            if dropped:
                raise ValueError(f"Gemini does not support these JSON schema rules: {', '.join(sorted(dropped))}")
            config_kwargs["response_mime_type"] = "application/json"
        elif llm_request.is_json_output:
            config_kwargs["response_mime_type"] = "application/json"

        system_instruction = "\n\n".join(system_parts) or None
        if system_instruction:
            config_kwargs["system_instruction"] = system_instruction

        return contents, types.GenerateContentConfig(**config_kwargs)

    def _handle_byok_and_credits(self, llm_request: LLMRequest, user: User):
        return self._resolve_credentials(
            llm_request.credential_name,
            llm_request.provider,
            llm_request.model,
            "text",
            user,
        )

    def _resolve_credentials(
        self,
        credential_name: str | None,
        provider: str,
        model: str,
        capability: str,
        user: User,
    ) -> tuple[str | None, str | None]:
        if is_byok(credential_name):
            credential = VaultCredentialManager().get_vault_credential_secret_by_name(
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
                raise HTTPException(400, "Invalid BYOK credentials")
            data = credential.get("data") or credential
            api_url = (data.get("Host") or "").strip() or (data.get("Url") or "").strip()
            return validate_byok_credentials(data.get("ApiKey"), api_url)

        if not CreditManagerService().has_sufficient_credits("gemini", user.access_token):
            raise HTTPException(400, "Insufficient credits")
        return self.api_key, self.api_url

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

    def _failed_response(
        self,
        llm_response: LLMResponse,
        start_time: float,
        error: str,
    ) -> LLMResponse:
        llm_response.status = "failed"
        llm_response.finish_reason = "error"
        llm_response.error = error
        llm_response.created_on = datetime.now(timezone.utc)
        llm_response.time_taken = round(time.perf_counter() - start_time, 2)
        return llm_response

    def _create_final_llm_response(
        self,
        llm_request: LLMRequest,
        default_llm_response_obj: LLMResponse,
        start_time: float,
        output,
        jwt: str,
        usage: GeminiUsage,
        finish_reason: str,
        space_id: str = None,
    ) -> LLMResponse:
        llm_response = default_llm_response_obj
        llm_response.output = output
        llm_response.status = self._map_gemini_finish_reason_to_status(finish_reason)
        llm_response.finish_reason = self._map_gemini_finish_reason_to_finish_reason(finish_reason)
        llm_response.created_on = datetime.now(timezone.utc)
        llm_response.time_taken = round(time.perf_counter() - start_time, 2)
        llm_response.input_tokens = usage.input_tokens
        llm_response.output_tokens = usage.candidate_tokens
        llm_response.input_cached_tokens = usage.cached_tokens
        llm_response.output_reasoning_tokens = usage.thoughts_tokens

        if not is_byok(llm_request.credential_name):
            if agent_has_fixed_credits(llm_request.ref_id, jwt):
                logger.info(f"Skipping platform credit usage for agent {llm_request.ref_id} (fixed credits).")
                return llm_response

            credit_usage_data = self._build_gemini_credit_usage(llm_request, llm_response, space_id)
            credit_manager = CreditManagerService()
            try:
                credit_manager.post_credit_usage(task="gemini", request=credit_usage_data, jwt=jwt)
                logger.info(f"Successfully posted credit usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post credit usage data for request ID {llm_request.ref_id}. Error: {str(e)}")
                raise HTTPException(status_code=500, detail=f"Failed to post credit usage: {str(e)}")

        else:
            try:
                byok_usage_data = self._build_gemini_byok_usage(llm_request, llm_response, space_id, jwt)
                byok_manager = ByokUsageManager()
                byok_manager.post_byok_usage(task="gemini", request=byok_usage_data, jwt=jwt)
                logger.info(f"Successfully posted BYOK usage data for request ID {llm_request.ref_id}.")
            except Exception as e:
                logger.error(f"Failed to post BYOK usage data for request ID {llm_request.ref_id}. Error: {str(e)}")

        return llm_response

    def _map_gemini_finish_reason_to_status(self, finish_reason: str) -> str:
        mapping = {
            "STOP": "completed",
            "MAX_TOKENS": "incomplete",
            "SAFETY": "content_filter",
            "RECITATION": "content_filter",
            "LANGUAGE": "content_filter",
            "BLOCKLIST": "content_filter",
            "PROHIBITED_CONTENT": "content_filter",
            "SPII": "content_filter",
            "IMAGE_SAFETY": "content_filter",
            "IMAGE_PROHIBITED_CONTENT": "content_filter",
            "IMAGE_RECITATION": "content_filter",
            "UNEXPECTED_TOOL_CALL": "failed",
            "TOO_MANY_TOOL_CALLS": "failed",
            "MISSING_THOUGHT_SIGNATURE": "failed",
            "IMAGE_OTHER": "failed",
            "NO_IMAGE": "failed",
            "OTHER": "failed",
            "MALFORMED_FUNCTION_CALL": "failed",
            "tool_calls": "tool_calls",
            "cancelled": "cancelled",
        }
        mapped_status = mapping.get(finish_reason)
        if mapped_status:
            return mapped_status
        logger.debug(f"Raw Gemini finish_reason: {finish_reason}")
        return "unknown"

    def _map_gemini_finish_reason_to_finish_reason(self, finish_reason: str) -> str:
        mapping = {
            "MAX_TOKENS": "max_output_tokens",
            "STOP": "stop",
            "SAFETY": "content_filter",
            "RECITATION": "content_filter",
            "LANGUAGE": "content_filter",
            "OTHER": "error",
            "BLOCKLIST": "content_filter",
            "PROHIBITED_CONTENT": "content_filter",
            "SPII": "content_filter",
            "MALFORMED_FUNCTION_CALL": "error",
            "IMAGE_SAFETY": "content_filter",
            "IMAGE_PROHIBITED_CONTENT": "content_filter",
            "IMAGE_OTHER": "error",
            "NO_IMAGE": "error",
            "IMAGE_RECITATION": "content_filter",
            "UNEXPECTED_TOOL_CALL": "error",
            "TOO_MANY_TOOL_CALLS": "error",
            "MISSING_THOUGHT_SIGNATURE": "error",
        }
        return mapping.get(finish_reason, None)

    def _build_gemini_credit_usage(self, llm_request: LLMRequest, llm_response: LLMResponse, space_id: str = None):
        model_name = (llm_request.model or "").strip().lower()
        input_tokens = max(getattr(llm_response, "input_tokens", 0) or 0, 0)
        output_tokens = max(getattr(llm_response, "output_tokens", 0) or 0, 0)
        cached_tokens = max(getattr(llm_response, "input_cached_tokens", 0) or 0, 0)

        GEMINI_MODEL_MAP = {
            "gemini-2.5-flash": {
                "input": "Gemini25FlashInput",
                "output": "Gemini25FlashOutput",
                "cache": "Gemini25FlashCached",
            },
            "gemini-2.5-flash-lite": {
                "input": "Gemini25FlashLiteInput",
                "output": "Gemini25FlashLiteOutput",
                "cache": "Gemini25FlashLiteCached",
            },
            "gemini-3.1-flash-lite": {
                "input": "Gemini31FlashLiteInput",
                "output": "Gemini31FlashLiteOutput",
                "cache": "Gemini31FlashLiteCached",
            },
        }

        service_map = GEMINI_MODEL_MAP.get(model_name)
        if not service_map:
            for key, value in GEMINI_MODEL_MAP.items():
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

        def build_entry(service_type, tokens):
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

        credit_usage = []
        if input_tokens > 0:
            credit_usage.append(build_entry(service_map["input"], input_tokens))
        if cached_tokens > 0:
            credit_usage.append(build_entry(service_map["cache"], cached_tokens))
        if output_tokens > 0:
            credit_usage.append(build_entry(service_map["output"], output_tokens))
        return credit_usage

    def _build_gemini_byok_usage(
        self,
        llm_request: LLMRequest,
        llm_response: LLMResponse,
        space_id: str = None,
        jwt: str = None,
    ):
        model_name = (llm_request.model or "").strip().lower()
        input_tokens = max(getattr(llm_response, "input_tokens", 0) or 0, 0)
        output_tokens = max(getattr(llm_response, "output_tokens", 0) or 0, 0)
        cached_tokens = max(getattr(llm_response, "input_cached_tokens", 0) or 0, 0)

        GEMINI_MODEL_MAP = {
            "gemini-2.5-flash": {
                "input": "Gemini25FlashInput",
                "output": "Gemini25FlashOutput",
                "cache": "Gemini25FlashCached",
            },
            "gemini-2.5-flash-lite": {
                "input": "Gemini25FlashLiteInput",
                "output": "Gemini25FlashLiteOutput",
                "cache": "Gemini25FlashLiteCached",
            },
            "gemini-3.1-flash-lite": {
                "input": "Gemini31FlashLiteInput",
                "output": "Gemini31FlashLiteOutput",
                "cache": "Gemini31FlashLiteCached",
            },
        }

        service_map = GEMINI_MODEL_MAP.get(model_name)
        if not service_map:
            for key, value in GEMINI_MODEL_MAP.items():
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

        byok_usage = []
        if input_tokens > 0:
            byok_usage.append(build_entry(service_map["input"], input_tokens))
        if cached_tokens > 0:
            byok_usage.append(build_entry(service_map["cache"], cached_tokens))
        if output_tokens > 0:
            byok_usage.append(build_entry(service_map["output"], output_tokens))
        return byok_usage

    async def generate_embeddings(self, embedding_request: EmbeddingRequest, user: User):
        logger.info(f"[EMBEDDING] Request sent to Gemini with model: {embedding_request.model}")

        api_key, api_url = self._resolve_credentials(
            embedding_request.credential_name,
            embedding_request.provider,
            embedding_request.model,
            "embedding",
            user,
        )
        start_time = time.perf_counter()
        input_texts = (
            embedding_request.input
            if isinstance(embedding_request.input, list)
            else [embedding_request.input]
        )

        try:
            client = build_client(api_key, api_url, EMBEDDING_TIMEOUT_SECONDS)
            try:
                response = await client.aio.models.embed_content(
                    model=embedding_request.model,
                    contents=embedding_contents(input_texts),
                )
            finally:
                await close_client(client)

            usage = usage_from_response(response)
            embedding_response = EmbeddingResponse(
                provider=embedding_request.provider,
                model=embedding_request.model,
                embeddings=embedding_vectors(response),
                created_on=datetime.now(timezone.utc),
                time_taken=round(time.perf_counter() - start_time, 2),
                input_tokens=usage.input_tokens if usage else 0,
                status="completed",
            )

            if not is_byok(embedding_request.credential_name):
                credit_usage = self._build_gemini_embedding_credit_usage(
                    embedding_request,
                    embedding_response,
                    user.space_id,
                )
                try:
                    CreditManagerService().post_credit_usage(
                        task="gemini",
                        request=credit_usage,
                        jwt=user.access_token,
                    )
                    logger.info("Gemini embedding credit usage posted successfully.")
                except Exception as e:
                    logger.error(f"Failed to post embedding credit usage: {str(e)}")
                    raise HTTPException(status_code=500, detail="Credit usage failed")
            else:
                byok_usage = self._build_gemini_embedding_byok_usage(
                    embedding_request,
                    embedding_response,
                    user.space_id,
                    user.access_token,
                )
                try:
                    if byok_usage:
                        ByokUsageManager().post_byok_usage(
                            task="gemini",
                            request=byok_usage,
                            jwt=user.access_token,
                        )
                    logger.info("Gemini embedding BYOK usage posted successfully.")
                except Exception as e:
                    logger.error(f"Failed to post embedding BYOK usage: {str(e)}")

            return embedding_response

        except Exception as e:
            log_exception(logger, e, "Gemini embedding error")
            return EmbeddingResponse(
                provider=embedding_request.provider,
                model=embedding_request.model,
                embeddings=[],
                status="failed",
                error=readable_error(e, api_key),
            )

    def _build_gemini_embedding_credit_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
    ):
        model_name = (embedding_request.model or "").strip().lower()
        input_tokens = max(embedding_response.input_tokens or 0, 0)
        GEMINI_EMBEDDING_MODEL_MAP = {
            "gemini-embedding-001": "GeminiEmbeddingV1",
            "gemini-embedding-2-preview": "GeminiEmbeddingV2Preview",
        }
        service_type = GEMINI_EMBEDDING_MODEL_MAP.get(model_name)
        return [{
            "ServiceType": service_type,
            "ConsumedUnit": input_tokens,
            "RefType": embedding_request.reference_type,
            "RefId": embedding_request.reference_id,
            "RefName": embedding_request.reference_name,
            "Action": embedding_request.action,
            "TriggeredByAgent": None,
            "SpaceId": space_id,
        }]

    def _build_gemini_embedding_byok_usage(
        self,
        embedding_request: EmbeddingRequest,
        embedding_response: EmbeddingResponse,
        space_id: str = None,
        jwt: str = None,
    ):
        model_name = (embedding_request.model or "").strip().lower()
        input_tokens = max(embedding_response.input_tokens or 0, 0)
        GEMINI_EMBEDDING_MODEL_MAP = {
            "gemini-embedding-001": "GeminiEmbeddingV1",
            "gemini-embedding-2-preview": "GeminiEmbeddingV2Preview",
        }
        service_type = GEMINI_EMBEDDING_MODEL_MAP.get(model_name)
        if not service_type or input_tokens <= 0:
            logger.warning(f"No embedding BYOK usage recorded for model {embedding_request.model}.")
            return []

        credential_name = resolve_credential_name(
            embedding_request.credential_name,
            jwt=jwt,
            provider=embedding_request.provider,
            model=embedding_request.model,
            capability="embedding",
        )
        return [{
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
        }]
