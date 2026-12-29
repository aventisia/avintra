"""Outbound GET requests shared by the live voice catalog adapters."""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, NoReturn
from urllib.parse import parse_qsl, urlparse, urlunparse

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.core.logger import logger
from app.features.custom_tools.custom_tool_executor import (
    ResponseTooLargeError,
    create_client,
    send_capped_request,
)
from app.features.custom_tools.url_guard import UnsafeUrlError, validate_public_http_url_async

_PROVIDER_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class ProviderCredential:
    """The key and address a live catalog call runs with."""

    api_base: str
    api_key: str = field(repr=False)
    platform_address: bool = False


def _client(credential: ProviderCredential) -> httpx.AsyncClient:
    if not credential.platform_address:
        return create_client()
    # IMPORTANT NOTE: a platform address is set by the operator and may be a
    # private proxy, which the public-host client would refuse.
    return httpx.AsyncClient(verify=settings.SSL_VERIFY, follow_redirects=False)


def validated_catalog_base(api_base: str, label: str) -> str:
    """Return the base URL, refusing one that is not a plain http(s) address."""
    base = api_base.strip()
    try:
        parsed = urlparse(base)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError
        _ = parsed.port
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=f"The {label} credential address is not a valid provider base URL.",
        ) from error
    return base


async def _require_public_catalog_url(url: str, label: str) -> None:
    try:
        await validate_public_http_url_async(url)
    except UnsafeUrlError as error:
        raise HTTPException(
            status_code=400,
            detail=f"The {label} credential address must be a public http(s) address.",
        ) from error


async def fetch_provider_json(
    url: str, credential: ProviderCredential, headers: dict[str, str], label: str
) -> Any:
    """GET one catalog page, guarding addresses a user supplied."""
    if not credential.platform_address:
        await _require_public_catalog_url(url, label)
    parsed = urlparse(url)
    request_url = urlunparse(parsed._replace(query=""))
    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    try:
        async with asyncio.timeout(_PROVIDER_TIMEOUT_SECONDS):
            async with _client(credential) as client:
                status_code, content = await send_capped_request(
                    client,
                    method="GET",
                    url=request_url,
                    headers=headers,
                    params=query_params,
                    json_body=None,
                )
    except UnsafeUrlError as error:
        raise HTTPException(
            status_code=400,
            detail=f"The {label} credential address must be a public http(s) address.",
        ) from error
    except httpx.InvalidURL as error:
        raise HTTPException(
            status_code=400,
            detail=f"The {label} credential address is not a valid provider base URL.",
        ) from error
    except ResponseTooLargeError as error:
        raise HTTPException(
            status_code=502,
            detail=f"The {label} voice catalog returned a response that is too large.",
        ) from error

    if not 200 <= status_code < 300:
        request = httpx.Request("GET", url)
        response = httpx.Response(status_code, request=request, content=content)
        raise httpx.HTTPStatusError(
            f"The {label} voice catalog returned status {status_code}.",
            request=request,
            response=response,
        )
    try:
        return json.loads(content)
    except (ValueError, UnicodeDecodeError) as error:
        raise HTTPException(
            status_code=502,
            detail=f"The {label} voice catalog returned an invalid response.",
        ) from error


def raise_provider_error(label: str, catalog: str, error: Exception) -> NoReturn:
    """Turn a failed catalog call into the HTTP error Studio shows."""
    logger.warning(
        "[LLM-V2] %s %s unavailable: %s", label, catalog, _error_summary(error)
    )
    if isinstance(error, HTTPException):
        raise error
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        # IMPORTANT NOTE: Gemini answers a bad key with 400, not 401.
        if status in {401, 403} or b"API_KEY_INVALID" in error.response.content:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"The {label} credential was rejected. "
                    "Check the selected credential."
                ),
            ) from error
        if status == 429:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"The {label} voice catalog rate limit was reached. "
                    "Try again later."
                ),
            ) from error
        if 400 <= status < 500:
            raise HTTPException(
                status_code=400,
                detail=f"The {label} voice catalog request was rejected by the provider.",
            ) from error
        raise HTTPException(
            status_code=502,
            detail=f"The {label} voice catalog is unavailable. Try again later.",
        ) from error
    raise HTTPException(
        status_code=502,
        detail=f"The {label} voice catalog is unavailable. Try again later.",
    ) from error


def _error_summary(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"{type(error).__name__} status={error.response.status_code}"
    return type(error).__name__
