# Live model discovery for OpenRouter.
#
# LiteLLM's catalog lists only a handful of OpenRouter models, so
# `GET /v2/llm/models?provider=openrouter` reads OpenRouter's own model API
# instead. The list is the same for any key; the credential only has to resolve.
# The request goes through the custom-tools client, which pins each connection to a
# validated public address, refuses redirects and caps the response size.
# Every model kind is returned (text, embedding, speech, transcription, image,
# video, rerank, decisions) except models past their expiration date.
from __future__ import annotations

import asyncio
import json
import math
from datetime import date, datetime, timezone
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

from app.core.logger import log_exception, logger
from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_executor import ResponseTooLargeError, create_client, send_capped_request
from app.features.custom_tools.url_guard import UnsafeUrlError

from .credentials import is_byok, resolve_credentials
from .schemas import ModelInfo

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
    api_key, base_url = _credential_key_and_base_url(credential_name, user)
    _require_http_base_url(base_url)
    payload = await _fetch_models_payload(base_url, api_key)

    today = datetime.now(timezone.utc).date()
    models: dict[str, ModelInfo] = {}
    for item in _items(payload):
        model = _to_model_info(item, today)
        if model and model.capability and (capability is None or model.capability == capability):
            models.setdefault(model.id, model)
    return [models[model_id] for model_id in sorted(models)]


def _credential_key_and_base_url(credential_name: str | None, user: User) -> tuple[str | None, str]:
    if not is_byok(credential_name):
        return None, OPENROUTER_DEFAULT_BASE_URL
    kwargs = resolve_credentials(OPENROUTER_PROVIDER, credential_name, user, for_listing=True).kwargs
    return kwargs.get("api_key"), kwargs.get("api_base") or OPENROUTER_DEFAULT_BASE_URL


def _require_http_base_url(base_url: str) -> None:
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=400, detail="The OpenRouter credential address is not a valid URL.")


async def _fetch_models_payload(base_url: str, api_key: str | None) -> object:
    url = f"{base_url.rstrip('/')}/models"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with asyncio.timeout(_MODELS_DEADLINE_SECONDS), create_client() as client:
            status_code, content = await send_capped_request(
                client,
                method="GET",
                url=url,
                headers=headers,
                params={"output_modalities": "all"},
                json_body=None,
            )
    except UnsafeUrlError as e:
        logger.error(f"[LLM-V2] OpenRouter credential address refused: {e}")
        raise HTTPException(
            status_code=400,
            detail="The OpenRouter credential address must be a public http(s) address.",
        ) from e
    except httpx.InvalidURL as e:
        raise HTTPException(status_code=400, detail="The OpenRouter credential address is not a valid URL.") from e
    except ResponseTooLargeError as e:
        logger.error("[LLM-V2] OpenRouter models response exceeded the size cap.")
        raise HTTPException(status_code=502, detail="OpenRouter returned a model list that is too large.") from e
    except (httpx.HTTPError, TimeoutError) as e:
        log_exception(logger, e, "[LLM-V2] OpenRouter models call failed: ")
        raise HTTPException(status_code=502, detail="Unable to reach OpenRouter to list models.") from e

    if status_code in (401, 403):
        raise HTTPException(status_code=400, detail="OpenRouter rejected the provided credential.")
    if status_code >= 400:
        logger.error(f"[LLM-V2] OpenRouter models returned status {status_code}.")
        raise HTTPException(status_code=502, detail="OpenRouter returned an error while listing models.")
    try:
        return json.loads(content)
    except ValueError as e:
        logger.error("[LLM-V2] OpenRouter models returned a non-JSON payload.")
        raise HTTPException(status_code=502, detail="OpenRouter returned an unreadable model list.") from e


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
