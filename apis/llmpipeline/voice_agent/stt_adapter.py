"""In-process speech-to-text for one LiveKit voice session.

Silero VAD still decides where each utterance ends. ``scribe_v2_realtime`` runs
through the ElevenLabs LiveKit plugin, the OpenAI ``gpt-4o`` transcribe models
through the OpenAI plugin's realtime transcription, and the Gemini transcribe
models through the Google plugin's Live transcription, so interim transcripts
and the turn final arrive over one websocket; every other model keeps LiveKit's
``StreamAdapter`` over the non-streaming LiteLLM adapter, so the worker never
loops back through the public ``/stt/transcribe`` endpoint.
"""

from __future__ import annotations

import base64
import io
import time
import wave
from typing import Awaitable, Callable
from urllib.parse import urlparse

from livekit import rtc
from livekit.agents import stt, utils, vad as vad_module
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN, APIConnectOptions, NotGivenOr
from livekit.plugins import elevenlabs, openai
from livekit.plugins.google.beta import GeminiSTT as GoogleGeminiSTT

from app.core.config import settings
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import is_byok, resolve_credentials
from app.features.litellm.core.provider_registry import normalize_provider
from app.features.litellm.core.schemas import STTRequest, STTResponse
from app.features.litellm.stt.litellm_stt_provider import LiteLLMSTTProvider

from .contracts import ERROR_CODE_CREDENTIALS_UNAVAILABLE
from .events import VoiceSessionEvents
from .metadata import VoiceJobClaims

STREAMING_STT_MODEL = "scribe_v2_realtime"
OPENAI_STREAMING_STT_MODELS = ("gpt-4o-transcribe", "gpt-4o-mini-transcribe")
OPENAI_API_HOST = "api.openai.com"
# IMPORTANT NOTE: the catalog lists the batch name, but only the Live variant
# streams; the batch endpoint has no incremental transcripts.
GEMINI_STREAMING_STT_MODEL = "gemini-3.5-transcribe-live"
GEMINI_STREAMING_STT_MODELS = ("gemini-3.5-transcribe", GEMINI_STREAMING_STT_MODEL)
GEMINI_LIVE_API_VERSION = "v1beta"
API_VERSION_SUFFIXES = ("/v1beta", "/v1beta1", "/v1alpha", "/v1")
STREAMING_STT_PROVIDER_LABELS = {
    "elevenlabs": "ElevenLabs",
    "openai": "OpenAI",
    "gemini": "Google Gemini",
}

Transcribe = Callable[[STTRequest, User], Awaitable[STTResponse]]


class STTConfigurationError(Exception):
    """A streaming STT provider cannot be executed; no provider call is made."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def uses_streaming_stt(request: STTRequest) -> bool:
    """True for a realtime ElevenLabs or Gemini model, or the caller's own OpenAI gpt-4o transcribe key."""

    provider = normalize_provider(request.provider)
    model = request.model.strip().lower()
    if provider == "elevenlabs":
        return model == STREAMING_STT_MODEL
    if provider == "gemini":
        return model in GEMINI_STREAMING_STT_MODELS
    # IMPORTANT NOTE: the platform catalog has no OpenAI STT models, so only a
    # caller's own key reaches OpenAI realtime transcription; whisper-1 and the
    # diarize model have no realtime streaming and keep the batch path.
    return (
        provider == "openai"
        and is_byok(request.credential_name)
        and model.startswith(OPENAI_STREAMING_STT_MODELS)
        and "diarize" not in model
    )


def is_streaming_adapter(pipeline_stt: object) -> bool:
    """True when the built STT streams its own interim and final transcripts."""

    return isinstance(pipeline_stt, (elevenlabs.STT, openai.STT, GoogleGeminiSTT))


def build_stt(
    *,
    request: STTRequest,
    user: User,
    vad: vad_module.VAD,
    events: VoiceSessionEvents | None = None,
) -> stt.STT:
    """Build a streaming STT when the model has one, else the batch adapter."""

    if uses_streaming_stt(request):
        streaming_stt = _build_streaming_stt(request, user)
        if streaming_stt is not None:
            return streaming_stt
    return stt.StreamAdapter(
        stt=LiteLLMSTT(request=request, user=user, events=events),
        vad=vad,
    )


def _build_streaming_stt(request: STTRequest, user: User) -> stt.STT | None:
    provider = normalize_provider(request.provider)
    try:
        credentials = resolve_credentials(
            request.provider,
            request.credential_name,
            user,
        )
    except Exception as error:
        raise STTConfigurationError(
            "The speech-to-text credential could not be resolved.",
            code=ERROR_CODE_CREDENTIALS_UNAVAILABLE,
        ) from error

    api_key = credentials.kwargs.get("api_key")
    if not api_key:
        raise STTConfigurationError(
            f"Streaming speech-to-text requires an {STREAMING_STT_PROVIDER_LABELS[provider]} API key.",
            code=ERROR_CODE_CREDENTIALS_UNAVAILABLE,
        )

    api_base = credentials.kwargs.get("api_base")
    if provider == "gemini":
        return _build_gemini_streaming_stt(request, api_key, api_base)
    if provider == "openai":
        return _build_openai_streaming_stt(request, api_key, api_base)
    return _build_elevenlabs_streaming_stt(api_key, api_base)


def _build_gemini_streaming_stt(
    request: STTRequest, api_key: str, api_base: str | None
) -> stt.STT:
    # IMPORTANT NOTE: google-genai defaults an API-key client to v1 and a base
    # URL with a trailing slash, but Live transcription is served on v1beta and
    # the doubled slash breaks the websocket path, so both are pinned here.
    base = (api_base or settings.GEMINI_API_URL).rstrip("/")
    for suffix in API_VERSION_SUFFIXES:
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    options: dict = {
        "api_key": api_key,
        "model": GEMINI_STREAMING_STT_MODEL,
        "http_options": {
            "base_url": base,
            "api_version": GEMINI_LIVE_API_VERSION,
        },
    }
    if request.language:
        options["language"] = request.language
    else:
        # An empty list means "detect the language", as on the batch path.
        options["language_codes"] = []
    return GoogleGeminiSTT(**options)


def _build_elevenlabs_streaming_stt(api_key: str, api_base: str | None) -> stt.STT:
    options: dict = {"api_key": api_key, "model": STREAMING_STT_MODEL}
    if api_base:
        # IMPORTANT NOTE: the plugin appends /speech-to-text/realtime to this base
        # and its own default ends in /v1; a vault URL without it
        # (e.g. https://api.elevenlabs.io) hits /speech-to-text/realtime and the
        # provider answers 403.
        base = api_base.rstrip("/")
        options["base_url"] = base if base.endswith("/v1") else f"{base}/v1"
    return elevenlabs.STT(**options)


def _build_openai_streaming_stt(
    request: STTRequest, api_key: str, api_base: str | None
) -> stt.STT | None:
    base_url = (api_base or settings.OPENAI_API_URL).rstrip("/")
    # IMPORTANT NOTE: only api.openai.com is known to serve the realtime
    # transcription websocket; an OpenAI-compatible gateway keeps the batch path
    # it already works on instead of leaving the caller unheard.
    if urlparse(base_url).hostname != OPENAI_API_HOST:
        logger.info(
            "[voice-agent] openai realtime transcription skipped for a custom api base; using batch stt"
        )
        return None

    options: dict = {
        "api_key": api_key,
        "base_url": base_url,
        "model": request.model,
        "use_realtime": True,
    }
    if request.language:
        options["language"] = request.language
    else:
        options["detect_language"] = True
    return openai.STT(**options)


def build_stt_request(claims: VoiceJobClaims, agent_settings: dict) -> STTRequest:
    """Build the request template; each utterance only replaces its audio input."""

    stt_settings = agent_settings.get("stt") or {}
    agent_name = agent_settings.get("agentName") or ""
    return STTRequest(
        provider=stt_settings.get("provider") or "",
        model=stt_settings.get("model") or "",
        input="",
        credential_name=stt_settings.get("credentialName") or None,
        ref_type="Agent",
        ref_id=str(claims.flow_id),
        ref_name=agent_name,
        action="AgentExecution",
    )


def build_user(claims: VoiceJobClaims) -> User:
    """Build the principal the STT provider uses for vault and credit calls."""

    return User(
        user_id=claims.user_id,
        username=claims.username or str(claims.user_id),
        email=claims.email or None,
        roles=[],
        tenant_id=claims.tenant_id,
        access_token=claims.worker_token,
        space_id=claims.space_id or None,
        env_type=claims.env_type,
    )


def _wav_data_uri(frame: rtc.AudioFrame) -> str:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(frame.num_channels)
        wav.setsampwidth(2)
        wav.setframerate(frame.sample_rate)
        wav.writeframes(bytes(frame.data))
    return "data:audio/wav;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


class LiteLLMSTT(stt.STT):
    """Non-streaming STT that LiveKit's ``StreamAdapter`` feeds per VAD utterance."""

    def __init__(
        self,
        *,
        request: STTRequest,
        user: User,
        transcribe: Transcribe | None = None,
        events: VoiceSessionEvents | None = None,
    ) -> None:
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self._request = request
        self._user = user
        self._transcribe = transcribe or LiteLLMSTTProvider().transcribe
        self._session_events = events

    @property
    def model(self) -> str:
        return self._request.model

    @property
    def provider(self) -> str:
        return self._request.provider

    async def _recognize_impl(
        self,
        buffer: utils.AudioBuffer,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> stt.SpeechEvent:
        if isinstance(buffer, list) and not buffer:
            self._report_empty_transcript()
            return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT)

        started_at = time.perf_counter()
        frame = utils.merge_frames(buffer)
        data_uri = _wav_data_uri(frame)
        encode_ms = round((time.perf_counter() - started_at) * 1000)
        request = self._request.model_copy(
            update={
                "input": data_uri,
                "language": language if utils.is_given(language) and language else self._request.language,
            }
        )

        try:
            response = await self._transcribe(request, self._user)
        except Exception as error:
            logger.warning("[voice-agent] speech-to-text failed: %s", type(error).__name__)
            self._report_empty_transcript()
            return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT)

        text = (response.output or "").strip()
        if not text:
            self._report_empty_transcript()
            return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT)

        if self._session_events is not None:
            self._session_events.stt_final(
                round((time.perf_counter() - started_at) * 1000),
                encode_ms=encode_ms,
                payload_kb=len(data_uri) // 1024,
                audio_ms=round(frame.duration * 1000),
                sample_rate=frame.sample_rate,
            )

        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(language=request.language or "", text=text)],
        )

    def _report_empty_transcript(self) -> None:
        if self._session_events is not None:
            self._session_events.empty_transcript()
