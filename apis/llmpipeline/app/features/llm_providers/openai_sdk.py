# OpenAI adapter: the one place that builds the official OpenAI client for text, embeddings, speech and images.
from __future__ import annotations

import hashlib
import json

import httpx
from openai import AsyncOpenAI, DefaultAsyncHttpxClient, OpenAIError

from app.core.config import settings
from app.features.llm_providers.llm_providers_utils import extract_error_message
from app.utils.errors import one_line, redact_secrets

GENERATION_TIMEOUT_SECONDS = 600.0
EMBEDDING_TIMEOUT_SECONDS = 300.0
PROMPT_CACHE_RETENTION = "24h"
_PROMPT_CACHE_PARAMS = ("prompt_cache_key", "prompt_cache_retention")
_UNSUPPORTED_CACHE_PARAMS: dict[tuple[str, str], frozenset[str]] = {}
_UNSUPPORTED_CACHE_PARAMS_LIMIT = 1024


def build_client(
    api_key: str | None,
    base_url: str | None,
    timeout: float | httpx.Timeout,
    http_client: httpx.AsyncClient | None = None,
) -> AsyncOpenAI:
    # IMPORTANT NOTE: retries stay off; the hand-written calls had none and a retry would repeat a billed request.
    # IMPORTANT NOTE: the stored URL receives the customer's key, so a redirect must never forward it to another address.
    # IMPORTANT NOTE: a passed http_client must not follow redirects, and closing this OpenAI client closes it, so never close one built on a shared pool.
    client = AsyncOpenAI(
        api_key=api_key or "",
        base_url=(base_url or settings.OPENAI_API_URL).rstrip("/"),
        timeout=timeout,
        max_retries=0,
        http_client=http_client or DefaultAsyncHttpxClient(follow_redirects=False),
    )
    # IMPORTANT NOTE: the library reads OPENAI_ORG_ID and OPENAI_PROJECT_ID from the environment; never send the platform's to a customer URL.
    client.organization = None
    client.project = None
    return client


def readable_error(error: Exception, api_key: str | None) -> str:
    return one_line(redact_secrets(extract_error_message(error), api_key))


class OpenAICallError(Exception):
    """A failed OpenAI call whose message is safe to show and whose status the callers read."""

    def __init__(self, message: str, status_code: int | None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def call_error(error: Exception, api_key: str | None) -> OpenAICallError:
    return OpenAICallError(readable_error(error, api_key), getattr(error, "status_code", None))


def prompt_cache_params(tenant_id: object, space_id: str | None, ref_type: str = "", ref_id: str = "") -> dict:
    material: list[str] = [str(tenant_id or ""), str(space_id or "")]
    identity = (ref_id or "").strip()
    if identity:
        material += [(ref_type or "").strip(), identity]
    digest = hashlib.sha256(json.dumps(material, separators=(",", ":")).encode()).hexdigest()[:48]
    return {"prompt_cache_key": f"avk1-{digest}", "prompt_cache_retention": PROMPT_CACHE_RETENTION}


def _cache_target(client, params: dict) -> tuple[str, str] | None:
    base_url = getattr(client, "base_url", None)
    if not base_url:
        return None
    return str(base_url).rstrip("/"), str(params.get("model") or "")


def _rejected_cache_params(error: OpenAIError) -> set[str]:
    if getattr(error, "status_code", None) not in (400, 422):
        return set()
    details: list[str] = []
    body = getattr(error, "body", None)
    inner = body.get("error") if isinstance(body, dict) and isinstance(body.get("error"), dict) else body
    if isinstance(inner, dict):
        details = [inner[key] for key in ("param", "code", "message") if isinstance(inner.get(key), str)]
    if not details:
        details.append(extract_error_message(error))
    text = " ".join(details).lower()
    rejected = {key for key in _PROMPT_CACHE_PARAMS if key in text}
    if "cache_key" in text or "cache key" in text:
        rejected.add("prompt_cache_key")
    if "cache_retention" in text or "cache retention" in text:
        rejected.add("prompt_cache_retention")
    if rejected:
        return rejected
    if "prompt_cache" in text or "prompt cache" in text or "cache hint" in text:
        return set(_PROMPT_CACHE_PARAMS)
    return set()


def _remember_unsupported_cache_params(target: tuple[str, str] | None, params: set[str]) -> None:
    if target is None or not params:
        return
    if target not in _UNSUPPORTED_CACHE_PARAMS and len(_UNSUPPORTED_CACHE_PARAMS) >= _UNSUPPORTED_CACHE_PARAMS_LIMIT:
        _UNSUPPORTED_CACHE_PARAMS.pop(next(iter(_UNSUPPORTED_CACHE_PARAMS)))
    _UNSUPPORTED_CACHE_PARAMS[target] = _UNSUPPORTED_CACHE_PARAMS.get(target, frozenset()) | frozenset(params)


async def create_response(client, params: dict):
    target = _cache_target(client, params)
    omitted = _UNSUPPORTED_CACHE_PARAMS.get(target, frozenset()) if target else frozenset()
    request_params = {key: value for key, value in params.items() if key not in omitted}
    learned: set[str] = set()
    while True:
        try:
            response = await client.responses.create(**request_params)
            _remember_unsupported_cache_params(target, learned)
            return response
        except OpenAIError as error:
            rejected = _rejected_cache_params(error)
            if not rejected or not any(key in request_params for key in rejected):
                raise
            drop = set(rejected)
            if "prompt_cache_key" in drop:
                drop.update(_PROMPT_CACHE_PARAMS)
            # IMPORTANT NOTE: only rejected cache hints are retried; generated calls still have no retry.
            request_params = {key: value for key, value in request_params.items() if key not in drop}
            learned.update(drop)


def finish_reason_of(response_data: dict) -> str:
    status = response_data.get("status")
    if status == "incomplete":
        reason = (response_data.get("incomplete_details") or {}).get("reason")
        return "content_filter" if reason == "content_filter" else "length"
    return "stop"
