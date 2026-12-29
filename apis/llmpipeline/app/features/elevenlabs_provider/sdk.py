# ElevenLabs speech and catalog calls for the platform, served by the official ElevenLabs library.
from __future__ import annotations

import re
from collections.abc import AsyncGenerator, Mapping
from contextlib import aclosing
from typing import Any, NamedTuple

import httpx
from elevenlabs.client import AsyncElevenLabs
from elevenlabs.core.api_error import ApiError

from app.core.config import settings
from app.core.http_clients import async_httpx_client
from app.utils.errors import friendly_error, one_line, redact_secrets

DEFAULT_TIMEOUT_SECONDS = 300.0
CATALOG_TIMEOUT_SECONDS = 10.0
_DEFAULT_BASE_URL = "https://api.elevenlabs.io"
_RETRY_OFF = {"max_retries": 0}
# IMPORTANT NOTE: the SDK buffers streaming audio into 1024-byte chunks unless chunk_size is None, which delays the first chunk of a voice reply.
_STREAM_REQUEST_OPTIONS = {"max_retries": 0, "chunk_size": None}
_MAX_ERROR_CHARS = 500
_VOICE_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
# IMPORTANT NOTE: callers of the v2 speech route may send these short names, which LiteLLM used to translate.
_VOICE_ALIASES = {
    "alloy": "21m00Tcm4TlvDq8ikWAM",
    "amber": "5Q0t7uMcjvnagumLfvZi",
    "ash": "AZnzlk1XvdvUeBnXmlld",
    "august": "D38z5RcWu1voky8WS1ja",
    "blue": "2EiwWnXFnvU5JabPnv8n",
    "coral": "9BWtsMINqrJLrRacOk9x",
    "lily": "EXAVITQu4vr4xnSDxMaL",
    "onyx": "29vD33N1CtxCmqQRPOHJ",
    "sage": "CwhRBWXzGAHq8TQ4Fs17",
    "verse": "CYw3kZ02Hs0563khs1Fj",
}


class ElevenLabsCallError(Exception):
    """A failed ElevenLabs call whose message is safe to show and whose status callers read."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class VoiceRecord(NamedTuple):
    id: str
    name: str
    sample: str | None


class ModelRecord(NamedTuple):
    model_id: str
    languages: tuple[tuple[str, str], ...]


def _base_url(api_base: str | None) -> str:
    base = (api_base or settings.ELEVENLABS_API_URL or "").strip().rstrip("/") or _DEFAULT_BASE_URL
    # IMPORTANT NOTE: the SDK appends /v1 itself, so a stored base already ending in /v1 would request /v1/v1.
    if base.endswith("/v1"):
        base = base[:-3].rstrip("/") or _DEFAULT_BASE_URL
    return base


def build_client(
    api_key: str | None,
    api_base: str | None,
    timeout: float | httpx.Timeout = DEFAULT_TIMEOUT_SECONDS,
    http_client: httpx.AsyncClient | None = None,
) -> AsyncElevenLabs:
    # IMPORTANT NOTE: an explicit key keeps the SDK from reading ELEVENLABS_API_KEY from the environment for a caller.
    # IMPORTANT NOTE: the SDK ignores follow_redirects when a client is supplied, and a stored BYOK base URL receives the customer key, so reject a client that follows redirects.
    # IMPORTANT NOTE: every call passes max_retries=0; the SDK defaults to two retries on 408/409/429/5xx, which
    # would repeat a billed speech request.
    client = http_client or async_httpx_client()
    if client.follow_redirects:
        raise ValueError("ElevenLabs HTTP calls must not follow redirects.")
    return AsyncElevenLabs(
        api_key=api_key or "",
        base_url=_base_url(api_base),
        timeout=timeout,
        httpx_client=client,
    )


def _detail_from_body(body: Any) -> str:
    if isinstance(body, str):
        text = body.strip()
        if not text or text.startswith("<"):
            return ""
        return text
    if isinstance(body, dict):
        for key in ("detail", "message", "error", "message_type"):
            if key in body:
                found = _detail_from_body(body[key])
                if found:
                    return found
        return ""
    if isinstance(body, (list, tuple)):
        for item in body:
            if isinstance(item, dict):
                for key in ("msg", "message", "detail", "error"):
                    value = item.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()
            found = _detail_from_body(item)
            if found:
                return found
    return ""


def _safe_text(candidate: str, api_key: str | None, status_code: int | None = None) -> str:
    safe = one_line(redact_secrets(candidate or "", api_key)).strip()
    if not safe or safe == "[hidden]":
        if status_code:
            return f"Error code: {status_code}"
        return "The provider returned an unknown error."
    if len(safe) > _MAX_ERROR_CHARS:
        safe = safe[: _MAX_ERROR_CHARS - 1].rstrip() + "…"
    return safe


def readable_error(error: Any, api_key: str | None = None) -> str:
    status = getattr(error, "status_code", None)
    if isinstance(error, ApiError):
        detail = _detail_from_body(error.body)
        if detail:
            return _safe_text(detail, api_key, status)
        if status:
            return f"Error code: {status}"
    if isinstance(error, (dict, list, tuple, str)):
        detail = _detail_from_body(error)
        if detail:
            return _safe_text(detail, api_key, status)
        if status:
            return f"Error code: {status}"
        return _safe_text(str(error), api_key, status)
    detail = getattr(error, "detail", None)
    if isinstance(detail, str) and detail.strip():
        return _safe_text(detail, api_key, status)
    candidate = getattr(error, "message", None) or friendly_error(error)
    return _safe_text(str(candidate), api_key, status)


def call_error(error: Exception, api_key: str | None) -> ElevenLabsCallError:
    return ElevenLabsCallError(readable_error(error, api_key), getattr(error, "status_code", None))


def voice_id_for_alias(voice: str) -> str:
    """Return the ElevenLabs voice id behind a short voice name, or the value unchanged."""
    name = voice.strip()
    return _VOICE_ALIASES.get(name.lower(), name)


def _checked_voice_id(voice: str) -> str:
    # IMPORTANT NOTE: the SDK puts the voice id into the URL path unescaped, so "../" would reach another endpoint.
    if not _VOICE_ID_PATTERN.fullmatch(voice):
        raise ElevenLabsCallError("Invalid ElevenLabs voice ID.", 400)
    return voice


async def transcribe(
    credentials: Mapping[str, Any],
    model: str,
    file: tuple[str, bytes, str],
    language: str | None = None,
    *,
    timeout: float | httpx.Timeout = DEFAULT_TIMEOUT_SECONDS,
    http_client: httpx.AsyncClient | None = None,
):
    api_key = str(credentials.get("api_key") or "")
    try:
        client = build_client(api_key, credentials.get("api_base"), timeout, http_client)
        kwargs: dict[str, Any] = {
            "model_id": model,
            "file": file,
            "request_options": _RETRY_OFF,
        }
        if language:
            kwargs["language_code"] = language
        return await client.speech_to_text.convert(**kwargs)
    except Exception as error:
        raise call_error(error, api_key) from None


async def synthesize(
    credentials: Mapping[str, Any],
    model: str,
    text: str,
    voice: str,
    speed: float,
    *,
    output_format: str | None = None,
    timeout: float | httpx.Timeout = DEFAULT_TIMEOUT_SECONDS,
    http_client: httpx.AsyncClient | None = None,
) -> bytes:
    api_key = str(credentials.get("api_key") or "")
    try:
        client = build_client(api_key, credentials.get("api_base"), timeout, http_client)
        kwargs: dict[str, Any] = {
            "voice_id": _checked_voice_id(voice),
            "text": text,
            "model_id": model,
            "voice_settings": {"speed": speed},
            "request_options": _RETRY_OFF,
        }
        if output_format:
            kwargs["output_format"] = output_format
        chunks = bytearray()
        stream = client.text_to_speech.convert(**kwargs)
        async with aclosing(stream):
            async for chunk in stream:
                chunks.extend(chunk)
        return bytes(chunks)
    except Exception as error:
        raise call_error(error, api_key) from None


async def stream_speech(
    credentials: Mapping[str, Any],
    model: str,
    text: str,
    voice: str,
    speed: float,
    *,
    http_client: httpx.AsyncClient | None = None,
    timeout: float | httpx.Timeout = DEFAULT_TIMEOUT_SECONDS,
    output_format: str | None = None,
) -> AsyncGenerator[bytes, None]:
    api_key = str(credentials.get("api_key") or "")
    try:
        client = build_client(api_key, credentials.get("api_base"), timeout, http_client)
        kwargs: dict[str, Any] = {
            "voice_id": _checked_voice_id(voice),
            "text": text,
            "model_id": model,
            "voice_settings": {"speed": speed},
            "request_options": _STREAM_REQUEST_OPTIONS,
        }
        if output_format:
            kwargs["output_format"] = output_format
        stream = client.text_to_speech.stream(**kwargs)
        async with aclosing(stream):
            async for chunk in stream:
                yield chunk
    except Exception as error:
        raise call_error(error, api_key) from None


async def list_voices(
    credentials: Mapping[str, Any],
    *,
    timeout: float | httpx.Timeout = CATALOG_TIMEOUT_SECONDS,
    http_client: httpx.AsyncClient | None = None,
) -> list[VoiceRecord]:
    api_key = str(credentials.get("api_key") or "")
    try:
        client = build_client(api_key, credentials.get("api_base"), timeout, http_client)
        response = await client.voices.get_all(request_options=_RETRY_OFF)
    except Exception as error:
        raise call_error(error, api_key) from None
    voices: list[VoiceRecord] = []
    for voice in getattr(response, "voices", None) or []:
        voice_id = getattr(voice, "voice_id", None)
        name = getattr(voice, "name", None)
        if not voice_id or not name:
            continue
        sample = getattr(voice, "preview_url", None)
        voices.append(
            VoiceRecord(
                id=str(voice_id),
                name=str(name),
                sample=str(sample) if sample else None,
            )
        )
    return voices


async def list_models(
    credentials: Mapping[str, Any],
    *,
    timeout: float | httpx.Timeout = CATALOG_TIMEOUT_SECONDS,
    http_client: httpx.AsyncClient | None = None,
) -> list[ModelRecord]:
    api_key = str(credentials.get("api_key") or "")
    try:
        client = build_client(api_key, credentials.get("api_base"), timeout, http_client)
        items = await client.models.list(request_options=_RETRY_OFF)
    except Exception as error:
        raise call_error(error, api_key) from None
    models: list[ModelRecord] = []
    for model in items or []:
        model_id = getattr(model, "model_id", None)
        if not model_id:
            continue
        languages: list[tuple[str, str]] = []
        for language in getattr(model, "languages", None) or []:
            language_id = getattr(language, "language_id", None)
            name = getattr(language, "name", None)
            if not language_id or not name:
                continue
            languages.append((str(language_id), str(name)))
        models.append(ModelRecord(model_id=str(model_id), languages=tuple(languages)))
    return models
