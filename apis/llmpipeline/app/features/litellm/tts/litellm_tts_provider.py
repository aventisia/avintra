# LiteLLM-backed Text-to-Speech provider.
#
# TTS supports both BYOK (a caller-supplied credential id) and the platform's
# environment credentials. The provider/model are validated with the same
# helpers used by Text Generation and Embeddings. Platform credits apply only
# for non-BYOK requests; BYOK requests are billed against the caller's own
# provider account.
from __future__ import annotations

import asyncio
import base64
import json
import re
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from typing import NamedTuple

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.core.http_clients import async_httpx_client
from app.core.logger import log_exception, logger
from app.features.auth.authenticated_user import User
from app.utils.errors import friendly_error

from ..core import openai_media
from ..core.background_usage import post_in_background
from ..core.credit_utils import (
    build_byok_entry,
    check_sufficient_credits,
    post_byok_usage,
    post_credit_usage,
    should_record_byok,
)
from ..core.credentials import CredentialResolution, is_byok, resolve_credential_name, resolve_credentials
from ..core.litellm_service import litellm_service
from ..core.provider_registry import (
    get_credit_service_type,
    normalize_provider,
    should_post_usage,
    strip_catalog_prefix,
    validate_model,
    validate_provider,
)
from ..core.schemas import PronunciationEntry, TTSRequest, TTSResponse
from .tts_base import BaseTextToSpeechProvider

STREAM_OUTPUT_FORMAT = "pcm_24000"
STREAMING_PROVIDERS = frozenset({"elevenlabs", "openai"})
STREAM_TIMEOUT = httpx.Timeout(30.0, connect=5.0)
# IMPORTANT NOTE: only the 3.8 Gemini TTS models take the headerless L16
# response format; the earlier models answer an encoded container.
GEMINI_STREAM_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")
GEMINI_API_VERSION_SUFFIXES = ("/v1beta", "/v1alpha", "/v1")
ENCODED_AUDIO_SIGNATURES = (b"ID3", b"RIFF", b"OggS", b"fLaC")


def supports_streaming(provider: str, model: str | None = None) -> bool:
    """True when the provider can stream raw PCM for a voice sentence."""

    provider = normalize_provider(provider)
    if provider == "gemini":
        return model is not None and any(
            family in model for family in GEMINI_STREAM_MODELS
        )
    return provider in STREAMING_PROVIDERS


class _StreamCall(NamedTuple):
    url: str
    headers: dict[str, str]
    params: dict[str, str]
    payload: dict
    sse: bool = False


def _elevenlabs_stream_call(tts_request: TTSRequest, kwargs: dict, api_key: str) -> _StreamCall:
    base = (kwargs.get("api_base") or settings.ELEVENLABS_API_URL).rstrip("/")
    # IMPORTANT NOTE: a vault URL may omit /v1, which ElevenLabs would reject.
    if not base.endswith("/v1"):
        base = f"{base}/v1"
    return _StreamCall(
        url=f"{base}/text-to-speech/{tts_request.voice_id}/stream",
        headers={"xi-api-key": api_key},
        params={"output_format": STREAM_OUTPUT_FORMAT},
        payload={
            "text": apply_pronunciations(tts_request.input, tts_request.pronunciations),
            "model_id": tts_request.model,
            "voice_settings": {
                "speed": tts_request.speed if tts_request.speed is not None else 1.0,
            },
        },
    )


def _gemini_stream_call(tts_request: TTSRequest, kwargs: dict, api_key: str) -> _StreamCall:
    base = (kwargs.get("api_base") or settings.GEMINI_API_URL).rstrip("/")
    # IMPORTANT NOTE: a vault URL may omit the API version, and the v1 endpoint
    # rejects speechConfig, so the request always targets v1beta.
    for suffix in GEMINI_API_VERSION_SUFFIXES:
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    # IMPORTANT NOTE: tenant model lists store LiteLLM IDs such as
    # "gemini/gemini-3.8-flash-tts", while the direct Gemini REST path takes the
    # bare model ID.
    model = strip_catalog_prefix(tts_request.model, tts_request.provider)
    voice = canonical_voice("gemini", tts_request.voice_id or "") or "Kore"
    return _StreamCall(
        url=f"{base}/v1beta/models/{model}:streamGenerateContent",
        headers={"x-goog-api-key": api_key},
        params={"alt": "sse"},
        payload={
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": apply_pronunciations(
                                tts_request.input, tts_request.pronunciations
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": voice}
                    }
                },
                "response_format": {"audio": {"mime_type": "AUDIO_L16"}},
            },
        },
        sse=True,
    )


_STREAM_CALLS = {
    "elevenlabs": _elevenlabs_stream_call,
    "gemini": _gemini_stream_call,
}


async def _gemini_pcm(response: httpx.Response) -> AsyncIterator[bytes]:
    """Yield the raw PCM inside Gemini's server-sent events.

    Each event carries one base64 inline-audio part; the request asks for L16 so
    the parts are headerless 24 kHz mono s16le samples, matching the voice
    worker's emitter.
    """

    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            continue
        payload = line[len("data:") :].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if error := event.get("error"):
            raise ValueError(error.get("message") or "The Gemini stream reported an error.")
        for candidate in event.get("candidates") or []:
            content = candidate.get("content") or {}
            for part in content.get("parts") or []:
                inline = part.get("inlineData") or {}
                encoded = inline.get("data")
                if not encoded:
                    continue
                mime = inline.get("mimeType") or ""
                if mime and not mime.startswith("audio/"):
                    continue
                yield base64.b64decode(encoded)


async def _http_audio(call: _StreamCall) -> AsyncGenerator[bytes, None]:
    async with async_httpx_client().stream(
        "POST",
        call.url,
        params=call.params,
        json=call.payload,
        headers=call.headers,
        timeout=STREAM_TIMEOUT,
    ) as response:
        response.raise_for_status()
        chunks = _gemini_pcm(response) if call.sse else response.aiter_bytes()
        async for chunk in chunks:
            yield chunk


def _stream_audio(tts_request: TTSRequest, kwargs: dict, api_key: str) -> AsyncGenerator[bytes, None]:
    if tts_request.provider == "openai":
        return openai_media.stream_speech(
            kwargs,
            tts_request.model,
            input=apply_pronunciations(tts_request.input, tts_request.pronunciations),
            voice=canonical_voice("openai", tts_request.voice_id or ""),
            speed=tts_request.speed if tts_request.speed is not None else 1.0,
            http_client=async_httpx_client(),
            timeout=STREAM_TIMEOUT,
        )
    return _http_audio(_STREAM_CALLS[tts_request.provider](tts_request, kwargs, api_key))


def canonical_voice(provider: str, voice: str) -> str:
    """Return the provider's canonical voice spelling.

    Gemini matches voice names case-sensitively ("Journey"), while the Studio
    sends them lowercase. Gemini custom voice ids are kept as they are.
    """

    if provider == "gemini" and voice and not voice.startswith("voice_"):
        stripped = voice.strip()
        return stripped[:1].upper() + stripped[1:]
    return voice


def apply_pronunciations(
    text: str,
    pronunciations: list[PronunciationEntry] | None,
) -> str:
    """Rewrite ``text`` with the configured pronunciation aliases.

    Matching is case-insensitive and applies the longest term first so a longer
    term is never shadowed by a shorter term contained in it. Missing terms or
    an empty list leave the text unchanged.
    """

    if not text or not pronunciations:
        return text

    entries = [
        (entry.term, entry.pronunciation)
        for entry in pronunciations
        if entry.term and entry.pronunciation
    ]
    if not entries:
        return text

    entries.sort(key=lambda pair: len(pair[0]), reverse=True)

    result = text
    for term, pronunciation in entries:
        result = re.sub(
            re.escape(term),
            lambda _match, replacement=pronunciation: replacement,
            result,
            flags=re.IGNORECASE,
        )

    return result


class LiteLLMTTSProvider(BaseTextToSpeechProvider):
    """TTS provider that delegates to LiteLLM's `aspeech`."""

    def __init__(self) -> None:
        # IMPORTANT NOTE: a voice call reuses one provider instance, so the credit
        # preflight and the streaming credential lookup run once per call; usage
        # still posts for every sentence, after its audio.
        self._credit_checks: dict[str, asyncio.Task[None]] = {}
        self._stream_credentials: dict[
            tuple[str, str, str, str], asyncio.Task[CredentialResolution]
        ] = {}

    async def warm(self, tts_request: TTSRequest, user: User) -> None:
        """Run the credit check and credential lookup before the first sentence.

        A failure here only means the first sentence pays for them; the request
        path raises the real error.
        """
        request = tts_request.model_copy(
            update={"provider": normalize_provider(tts_request.provider)}
        )
        try:
            if not is_byok(request.credential_name):
                await self._check_platform_credits(request, user)
            if supports_streaming(request.provider, request.model):
                await self._credentials_for_stream(request, user)
        except Exception as exc:
            logger.warning(f"[LLM-TTS] warm-up skipped | error={type(exc).__name__}")

    async def synthesize(self, tts_request: TTSRequest, user: User) -> TTSResponse:
        """Synthesize speech using BYOK or the platform's environment credentials.

        A real credential name means those credentials are fetched from the
        vault and used exclusively. Otherwise the request runs on the platform's
        environment credentials and platform credits apply.
        """
        start_time = time.perf_counter()

        # IMPORTANT NOTE: Studio voice settings store the provider as
        # "googlegemini"; LiteLLM only accepts "gemini".
        tts_request.provider = normalize_provider(tts_request.provider)
        # Validate the provider/model with the request's credential mode.
        validate_provider(tts_request.provider, tts_request.credential_name)
        validate_model(tts_request.provider, tts_request.model, tts_request.credential_name)

        if not is_byok(tts_request.credential_name):
            await self._check_platform_credits(tts_request, user)

        try:
            # Apply pronunciation aliases before synthesis so the provider speaks
            # the intended pronunciation.
            synthesis_input = apply_pronunciations(
                tts_request.input,
                tts_request.pronunciations,
            )
            # Delegate the actual synthesis to the LiteLLM transport.
            audio_bytes = await litellm_service.synthesize(
                tts_request.provider,
                tts_request.model,
                input=synthesis_input,
                voice=canonical_voice(tts_request.provider, tts_request.voice_id or ""),
                speed=tts_request.speed if tts_request.speed is not None else 1.0,
                credential_name=tts_request.credential_name,
                user=user,
            )
        except HTTPException:
            # Pass through provider-requested errors (e.g. 400 validation).
            raise
        except Exception as exc:
            # Normalize unexpected provider failures into a friendly 502.
            log_exception(logger, exc, "[LLM-TTS] synthesis error")
            raise HTTPException(
                status_code=502,
                detail=(
                    f"The request could not be processed by provider "
                    f"'{tts_request.provider}' for model '{tts_request.model}'. {friendly_error(exc)}"
                ),
            )

        response = self._final_response(tts_request, start_time, audio_bytes)
        post_in_background(self._post_usage, tts_request, user)
        return response

    async def stream_synthesize(
        self, tts_request: TTSRequest, user: User
    ) -> AsyncIterator[bytes]:
        """Stream raw 24 kHz mono s16le PCM from ElevenLabs, OpenAI or Gemini 3.8.

        Billing starts with the first audio chunk, so a provider failure before
        audio never bills a request the caller's fallback will re-run, and the
        post runs in the background so the chunk reaches the caller first.
        """
        tts_request.provider = normalize_provider(tts_request.provider)
        if not supports_streaming(tts_request.provider, tts_request.model):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Streaming text-to-speech is supported for ElevenLabs, OpenAI "
                    "and the Gemini 3.8 TTS models."
                ),
            )
        validate_provider(tts_request.provider, tts_request.credential_name)
        validate_model(tts_request.provider, tts_request.model, tts_request.credential_name)

        if not is_byok(tts_request.credential_name):
            await self._check_platform_credits(tts_request, user)

        credentials = await self._credentials_for_stream(tts_request, user)
        api_key = credentials.kwargs.get("api_key")
        if not api_key:
            raise HTTPException(status_code=400, detail="No valid credentials found.")
        audio = _stream_audio(tts_request, credentials.kwargs, api_key)

        billed = False
        try:
            # IMPORTANT NOTE: an interrupted sentence must close the provider reply now, not when the inner generator is collected.
            async with aclosing(audio):
                async for chunk in audio:
                    if not billed:
                        # IMPORTANT NOTE: an OpenAI-compatible server may ignore the
                        # PCM format; playing its MP3 or WAV bytes as samples would be
                        # noise, so the caller's fallback re-runs the sentence instead.
                        if chunk.startswith(ENCODED_AUDIO_SIGNATURES):
                            raise ValueError("The provider answered encoded audio instead of PCM.")
                        billed = True
                        post_in_background(self._post_usage, tts_request, user)
                    yield chunk
        except HTTPException:
            raise
        except Exception as exc:
            log_exception(logger, exc, "[LLM-TTS] streaming synthesis error")
            raise HTTPException(
                status_code=502,
                detail=(
                    f"The request could not be processed by provider "
                    f"'{tts_request.provider}' for model '{tts_request.model}'. {friendly_error(exc)}"
                ),
            )

    async def _credentials_for_stream(
        self, tts_request: TTSRequest, user: User
    ) -> CredentialResolution:
        key = (
            tts_request.provider,
            tts_request.model,
            tts_request.credential_name or "",
            user.access_token or "",
        )
        return await self._shared(
            self._stream_credentials,
            key,
            lambda: asyncio.to_thread(
                resolve_credentials,
                tts_request.provider,
                tts_request.credential_name,
                user,
                model=tts_request.model,
                capability="tts",
            ),
        )

    async def _check_platform_credits(self, tts_request: TTSRequest, user: User) -> None:
        """Verify the request is eligible for platform-credit billing.

        Only platform-keyed requests are billed against the platform, so the
        platform account must have sufficient credits to proceed.
        """
        key = f"{tts_request.provider}|{tts_request.credential_name or ''}|{user.access_token or ''}"
        await self._shared(
            self._credit_checks,
            key,
            lambda: asyncio.to_thread(
                check_sufficient_credits,
                tts_request.credential_name,
                tts_request.provider,
                user.access_token,
            ),
        )

    @staticmethod
    async def _shared(running, key, start):
        # IMPORTANT NOTE: the warm-up and the first sentence can ask for the same
        # lookup at once; they must share one run, and a failed run must not be
        # remembered. Shielded so one caller being cancelled keeps it for the rest.
        task = running.get(key)
        if task is None:
            task = asyncio.ensure_future(start())
            running[key] = task
        try:
            return await asyncio.shield(task)
        except BaseException:
            if task.done() and running.get(key) is task and (
                task.cancelled() or task.exception() is not None
            ):
                del running[key]
            raise

    def _final_response(
        self,
        tts_request: TTSRequest,
        start_time: float,
        audio_bytes: bytes,
    ) -> TTSResponse:
        return TTSResponse(
            provider=tts_request.provider,
            model=tts_request.model,
            output=base64.b64encode(audio_bytes).decode("utf-8"),
            status="completed",
            stream=False,
            credential_name=tts_request.credential_name,
            time_taken=round(time.perf_counter() - start_time, 2),
            token_count=len(tts_request.input),
            ref_id=tts_request.ref_id,
            ref_type=tts_request.ref_type,
            ref_name=tts_request.ref_name,
            action=tts_request.action,
        )

    def _post_usage(self, tts_request: TTSRequest, user: User) -> None:
        # Post credit usage only for platform-keyed requests.
        if should_post_usage(tts_request.credential_name):
            try:
                # Bill based on the number of characters synthesized.
                post_credit_usage(tts_request, tts_request.provider, "service", len(tts_request.input), user.access_token, user.space_id)
            except Exception as exc:
                # Billing is best-effort: the audio already exists, so a failed
                # posting must not turn it into an error response.
                logger.warning(f"Failed to post TTS credit usage | error={exc}")
        # Post BYOK usage for caller's own key requests.
        if should_record_byok(tts_request.credential_name):
            try:
                # Resolve the vault credential name for attribution.
                resolved_name = resolve_credential_name(
                    tts_request.credential_name,
                    user,
                    provider=tts_request.provider,
                    model=tts_request.model,
                    capability="tts",
                )
                service = get_credit_service_type(tts_request.provider, tts_request.model, "service")
                if service:
                    entry = build_byok_entry(
                        service,
                        tts_request.provider,
                        tts_request.model,
                        len(tts_request.input),
                        "Characters",
                        tts_request.credential_name,
                        tts_request.ref_type,
                        tts_request.ref_id,
                        tts_request.ref_name,
                        tts_request.action,
                        triggered_by_agent=tts_request.ref_name,
                        space_id=user.space_id,
                        display_name=resolved_name,
                    )
                    post_byok_usage(tts_request.provider, [entry], user.access_token)
            except Exception as exc:
                logger.error(f"Failed to post TTS BYOK usage | error={exc}")
