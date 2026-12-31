# OpenRouter client: the one place that builds the official OpenAI-library client for text, embeddings and discovery.
from __future__ import annotations

import httpx
from openai import AsyncOpenAI, OpenAIError

from app.core.config import settings
from app.features.custom_tools.custom_tool_executor import PublicHostTransport
from app.features.litellm.core.provider_registry import strip_catalog_prefix
from app.features.llm_providers.llm_providers_utils import extract_error_message
from app.utils.errors import MAX_ERROR_MESSAGE_CHARS, one_line, redact_secrets

GENERATION_TIMEOUT_SECONDS = 600.0
EMBEDDING_TIMEOUT_SECONDS = 300.0


def validate_base_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    try:
        parsed = httpx.URL(url)
        port = parsed.port
    except Exception as error:
        raise ValueError("OpenRouter base URL is not a valid http(s) URL.") from error
    if parsed.scheme not in ("http", "https") or not parsed.host:
        raise ValueError("OpenRouter base URL is not a valid http(s) URL.")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("OpenRouter base URL is not a valid http(s) URL.")
    return url


def build_client(
    api_key: str | None,
    base_url: str | None,
    timeout: float | httpx.Timeout,
    http_client: httpx.AsyncClient | None = None,
    *,
    allow_anonymous: bool = False,
) -> AsyncOpenAI:
    key = api_key or ""
    # IMPORTANT NOTE: admin_api_key is pinned to "" so OPENAI_ADMIN_KEY cannot leak in, which also
    # satisfies the library's own credential check, so a missing key is rejected here instead.
    if not key and not allow_anonymous:
        raise OpenAIError("Missing credentials. Please pass an `api_key`.")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    url = validate_base_url(base_url or settings.OPENROUTER_API_URL)
    # IMPORTANT NOTE: retries stay off; the hand-written calls had none and a retry would repeat a billed request.
    # IMPORTANT NOTE: the stored URL receives the customer's key, so a redirect must never forward it to another address.
    # IMPORTANT NOTE: a passed http_client must not follow redirects and must pin public addresses, and closing this OpenAI client closes it, so never close one built on a shared pool.
    # IMPORTANT NOTE: environment proxies are disabled so the public-address guard always validates and connects to the target host, never a proxy that could reach internal hosts.
    # IMPORTANT NOTE: the guard transport is an `httpx` one, so the client must be `httpx` too, not the library's default `httpx2` client.
    if http_client is None:
        http_client = httpx.AsyncClient(
            transport=PublicHostTransport(verify=settings.SSL_VERIFY),
            follow_redirects=False,
            trust_env=False,
        )
    client = AsyncOpenAI(
        api_key=key,
        admin_api_key="",
        base_url=url,
        timeout=timeout,
        max_retries=0,
        http_client=http_client,
        default_headers=headers or None,
        _enforce_credentials=bool(key) or not allow_anonymous,
    )
    # IMPORTANT NOTE: the library reads OPENAI_ORG_ID, OPENAI_PROJECT_ID and OPENAI_CUSTOM_HEADERS from the environment; never send OpenAI's platform values or custom headers to OpenRouter or a customer URL.
    client.organization = None
    client.project = None
    client._custom_headers = dict(headers)
    return client


def _model_name(model: str) -> str:
    model_id = (model or "").strip()
    bare = strip_catalog_prefix(model_id, "openrouter")
    return bare if "/" in bare else model_id


def readable_error(error: Exception, api_key: str | None) -> str:
    return one_line(redact_secrets(extract_error_message(error), api_key))


def response_dict(response) -> dict:
    if isinstance(response, dict):
        return response
    dump = getattr(response, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    raise TypeError(f"Unsupported response type: {type(response).__name__}")


def raise_if_failed(response_data: dict) -> None:
    """Raise when OpenRouter reports a failed generation inside an HTTP 200 reply."""
    choices = response_data.get("choices") or []
    choice = choices[0] if choices and isinstance(choices[0], dict) else {}
    error = response_data.get("error") or choice.get("error")
    if not error and choice.get("finish_reason") != "error":
        return
    message = error.get("message") if isinstance(error, dict) else error
    if not isinstance(message, str) or not message.strip() or len(message) > MAX_ERROR_MESSAGE_CHARS:
        message = "OpenRouter could not complete the request."
    raise RuntimeError(message)
