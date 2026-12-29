# Live model discovery for OpenRouter through the official OpenAI-library client.
#
# LiteLLM's catalog lists only a handful of OpenRouter models, so
# `GET /v2/llm/models?provider=openrouter` reads OpenRouter's own model API
# instead. The list is the same for any key; the credential only has to resolve.
# Every connection is pinned to a validated public address, redirects are
# refused, responses are capped at 5 MB and the whole call has a 30 s deadline.
# Every model kind is returned (text, embedding, speech, transcription, image,
# video, rerank, decisions) except models past their expiration date.
from __future__ import annotations

import asyncio
import json
import math
from datetime import date, datetime, timezone

import httpx
from fastapi import HTTPException
from openai import OpenAIError, omit

from app.core.config import settings
from app.core.logger import log_exception, logger
from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_executor import (
    MAX_RESPONSE_BYTES,
    PublicHostTransport,
    ResponseTooLargeError,
)
from app.features.custom_tools.url_guard import UnsafeUrlError
from app.features.litellm.core.credentials import is_byok, resolve_credentials
from app.features.litellm.core.schemas import ModelInfo

from .sdk import build_client, validate_base_url

OPENROUTER_PROVIDER = "openrouter"
OPENROUTER_DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"

_MODELS_DEADLINE_SECONDS = 30.0

# IMPORTANT NOTE: order matters; the first output modality found decides the capability,
# so a model that outputs text alongside images, audio or video stays a Text model.
_CAPABILITY_BY_OUTPUT_MODALITY: tuple[tuple[str, str], ...] = (
    ("text", "text"),
    ("embeddings", "embedding"),
    ("speech", "tts"),
    ("transcription", "stt"),
    ("image", "image_generation"),
    ("video", "video_generation"),
    ("rerank", "rerank"),
    ("decisions", "decisions"),
    ("audio", "tts"),
)


class _CappedAsyncByteStream(httpx.AsyncByteStream):
    def __init__(self, stream: httpx.AsyncByteStream) -> None:
        self._stream = stream

    async def __aiter__(self):
        total = 0
        async for chunk in self._stream:
            total += len(chunk)
            if total > MAX_RESPONSE_BYTES:
                await self._stream.aclose()
                raise ResponseTooLargeError()
            yield chunk

    async def aclose(self) -> None:
        await self._stream.aclose()


class _CappedTransport(httpx.AsyncBaseTransport):
    def __init__(self, transport: httpx.AsyncBaseTransport) -> None:
        self._transport = transport

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self._transport.handle_async_request(request)
        if response.status_code >= 300:
            # IMPORTANT NOTE: the client reads and decompresses an error body in full, past the size cap; only the status is used, so drop the body.
            await response.aclose()
            return httpx.Response(response.status_code, request=request)
        if response.stream is not None:
            response.stream = _CappedAsyncByteStream(response.stream)
        return response

    async def aclose(self) -> None:
        await self._transport.aclose()


def create_client() -> httpx.AsyncClient:
    """Create a capped HTTP client whose connections are pinned to validated public addresses."""
    return httpx.AsyncClient(
        timeout=_MODELS_DEADLINE_SECONDS,
        follow_redirects=False,
        verify=settings.SSL_VERIFY,
        transport=_CappedTransport(PublicHostTransport(verify=settings.SSL_VERIFY)),
    )


async def discover_openrouter_models(
    credential_name: str | None,
    user: User,
    capability: str | None = None,
) -> list[ModelInfo]:
    """List OpenRouter's current models with the credential's key and address.

    Without a credential the public listing is read anonymously. Raises
    `HTTPException` for an unresolvable credential or a non-public credential
    address (400), a rejected key (400), and an unreachable or failing OpenRouter (502).
    """
    api_key, base_url = await _credential_key_and_base_url(credential_name, user)
    _require_http_base_url(base_url)
    payload = await _fetch_models_payload(base_url, api_key)

    today = datetime.now(timezone.utc).date()
    models: dict[str, ModelInfo] = {}
    for item in _items(payload):
        model = _to_model_info(item, today)
        if model and model.capability and (capability is None or model.capability == capability):
            models.setdefault(model.id, model)
    return [models[model_id] for model_id in sorted(models)]


async def _credential_key_and_base_url(credential_name: str | None, user: User) -> tuple[str | None, str]:
    if not is_byok(credential_name):
        return None, OPENROUTER_DEFAULT_BASE_URL
    # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it off the event loop.
    resolution = await asyncio.to_thread(
        resolve_credentials, OPENROUTER_PROVIDER, credential_name, user, for_listing=True
    )
    kwargs = resolution.kwargs
    return kwargs.get("api_key"), kwargs.get("api_base") or OPENROUTER_DEFAULT_BASE_URL


def _require_http_base_url(base_url: str) -> None:
    try:
        validate_base_url(base_url)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="The OpenRouter credential address is not a valid URL.",
        ) from error


def _contains(error: BaseException | None, kind: type[BaseException]) -> bool:
    seen: set[int] = set()
    stack = [error]
    while stack:
        current = stack.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, kind):
            return True
        stack.append(current.__cause__)
        stack.append(current.__context__)
    return False


def _too_large() -> HTTPException:
    logger.error("[LLM-V2] OpenRouter models response exceeded the size cap.")
    return HTTPException(status_code=502, detail="OpenRouter returned a model list that is too large.")


async def _read_capped_response(api_response) -> bytes:
    buffer = bytearray()
    async for chunk in api_response.iter_bytes():
        if len(buffer) + len(chunk) > MAX_RESPONSE_BYTES:
            raise ResponseTooLargeError()
        buffer.extend(chunk)
    return bytes(buffer)


async def _fetch_models_payload(base_url: str, api_key: str | None) -> object:
    try:
        async with asyncio.timeout(_MODELS_DEADLINE_SECONDS):
            http_client = create_client()
            try:
                client = build_client(
                    api_key,
                    base_url,
                    _MODELS_DEADLINE_SECONDS,
                    http_client=http_client,
                    allow_anonymous=True,
                )
            except Exception:
                await http_client.aclose()
                raise
            async with client:
                extra_headers = {"Authorization": omit} if not api_key else None
                async with client.models.with_streaming_response.list(
                    extra_query={"output_modalities": "all"},
                    extra_headers=extra_headers,
                ) as api_response:
                    content = await _read_capped_response(api_response)
    except HTTPException:
        raise
    except UnsafeUrlError as error:
        logger.error(f"[LLM-V2] OpenRouter credential address refused: {error}")
        raise HTTPException(
            status_code=400,
            detail="The OpenRouter credential address must be a public http(s) address.",
        ) from error
    except ResponseTooLargeError as error:
        raise _too_large() from error
    except (httpx.InvalidURL, ValueError) as error:
        raise HTTPException(
            status_code=400,
            detail="The OpenRouter credential address is not a valid URL.",
        ) from error
    except OpenAIError as error:
        if _contains(error, ResponseTooLargeError):
            raise _too_large() from error
        if _contains(error, UnsafeUrlError):
            logger.error("[LLM-V2] OpenRouter credential address refused.")
            raise HTTPException(
                status_code=400,
                detail="The OpenRouter credential address must be a public http(s) address.",
            ) from error
        status = getattr(error, "status_code", None)
        if status in (401, 403):
            raise HTTPException(status_code=400, detail="OpenRouter rejected the provided credential.") from error
        if status is not None:
            logger.error(f"[LLM-V2] OpenRouter models returned status {status}.")
            raise HTTPException(
                status_code=502,
                detail="OpenRouter returned an error while listing models.",
            ) from error
        log_exception(logger, error, "[LLM-V2] OpenRouter models call failed: ")
        raise HTTPException(status_code=502, detail="Unable to reach OpenRouter to list models.") from error
    except (httpx.HTTPError, TimeoutError) as error:
        if _contains(error, ResponseTooLargeError):
            raise _too_large() from error
        if _contains(error, UnsafeUrlError):
            logger.error("[LLM-V2] OpenRouter credential address refused.")
            raise HTTPException(
                status_code=400,
                detail="The OpenRouter credential address must be a public http(s) address.",
            ) from error
        log_exception(logger, error, "[LLM-V2] OpenRouter models call failed: ")
        raise HTTPException(status_code=502, detail="Unable to reach OpenRouter to list models.") from error

    try:
        return json.loads(content)
    except ValueError as error:
        logger.error("[LLM-V2] OpenRouter models returned a non-JSON payload.")
        raise HTTPException(status_code=502, detail="OpenRouter returned an unreadable model list.") from error


def _items(payload: object) -> list[dict]:
    data = payload.get("data") if isinstance(payload, dict) else None
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _to_model_info(item: dict, today: date) -> ModelInfo | None:
    model_id = item.get("id")
    if not isinstance(model_id, str) or not model_id or _is_expired(item.get("expiration_date"), today):
        return None

    architecture = item.get("architecture") or {}
    inputs = _modalities(architecture.get("input_modalities"))
    outputs = _modalities(architecture.get("output_modalities"))
    parameters = item.get("supported_parameters") or []
    pricing = item.get("pricing") or {}
    top_provider = item.get("top_provider") or {}
    return ModelInfo(
        id=model_id,
        provider=OPENROUTER_PROVIDER,
        capability=_capability(outputs),
        max_input_tokens=_int(item.get("context_length")),
        max_output_tokens=_int(top_provider.get("max_completion_tokens")),
        input_cost_per_token=_float(pricing.get("prompt")),
        output_cost_per_token=_float(pricing.get("completion")),
        cache_read_input_token_cost=_float(pricing.get("input_cache_read")),
        supports_function_calling="tools" in parameters,
        supports_vision="image" in inputs,
        supports_response_schema="response_format" in parameters or "structured_outputs" in parameters,
        metadata={
            "name": item.get("name"),
            "supported_modalities": list(dict.fromkeys([*inputs, *outputs])),
            "supported_parameters": parameters,
            **_cache_write_cost(pricing),
        },
    )


def _cache_write_cost(pricing: dict) -> dict:
    cost = _float(pricing.get("input_cache_write"))
    return {} if cost is None else {"cache_creation_input_token_cost": cost}


def _capability(outputs: list[str]) -> str | None:
    for modality, capability in _CAPABILITY_BY_OUTPUT_MODALITY:
        if modality in outputs:
            return capability
    return None


def _modalities(value: object) -> list[str]:
    return [m for m in value if isinstance(m, str)] if isinstance(value, list) else []


def _is_expired(expiration_date: object, today: date) -> bool:
    if not isinstance(expiration_date, str):
        return False
    try:
        return date.fromisoformat(expiration_date[:10]) < today
    except ValueError:
        return False


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _float(value: object) -> float | None:
    try:
        number = float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
    return number if number is not None and math.isfinite(number) and number >= 0 else None
