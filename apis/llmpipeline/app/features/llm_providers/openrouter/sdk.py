# OpenRouter client: the one place that builds the official OpenAI-library client for text, embeddings and discovery.
from __future__ import annotations

import httpx
from openai import AsyncOpenAI, DefaultAsyncHttpxClient, OpenAIError

from app.core.config import settings
from app.features.custom_tools.url_guard import UnsafeUrlError, resolve_public_addresses_async
from app.features.llm_providers.llm_providers_utils import extract_error_message
from app.utils.errors import one_line, redact_secrets

GENERATION_TIMEOUT_SECONDS = 600.0
EMBEDDING_TIMEOUT_SECONDS = 300.0


class _PublicAddressBackend:
    """Wrap a connection backend so every connect resolves and pins a validated public address."""

    def __init__(self, backend) -> None:
        self._backend = backend

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ):
        addresses = await resolve_public_addresses_async(host)
        last_error: Exception | None = None
        for address in addresses:
            try:
                return await self._backend.connect_tcp(
                    str(address),
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except Exception as error:
                last_error = error
        raise UnsafeUrlError("The upstream host could not be reached.") from last_error

    def __getattr__(self, name: str):
        return getattr(self._backend, name)


def _pin_public_client(client) -> None:
    transports = [getattr(client, "_transport", None)]
    mounts = getattr(client, "_mounts", None)
    if isinstance(mounts, dict):
        transports.extend(transport for transport in mounts.values() if transport is not None)
    seen: set[int] = set()
    for transport in transports:
        if transport is None or id(transport) in seen:
            continue
        seen.add(id(transport))
        pool = getattr(transport, "_pool", None)
        backend = getattr(pool, "_network_backend", None)
        if backend is not None and not isinstance(backend, _PublicAddressBackend):
            pool._network_backend = _PublicAddressBackend(backend)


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
    if http_client is None:
        http_client = DefaultAsyncHttpxClient(follow_redirects=False, trust_env=False)
        # IMPORTANT NOTE: text/embedding customer URLs use the same public-address guard as discovery so a customer credential cannot reach internal hosts.
        _pin_public_client(http_client)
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
    name = model.strip()
    prefix = "openrouter/"
    return name[len(prefix):] if name.startswith(prefix) else name


def readable_error(error: Exception, api_key: str | None) -> str:
    return one_line(redact_secrets(extract_error_message(error), api_key))


def response_dict(response) -> dict:
    if isinstance(response, dict):
        return response
    dump = getattr(response, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    raise TypeError(f"Unsupported response type: {type(response).__name__}")
