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

import asyncio
import base64
import contextlib
import io
import time
import wave
from dataclasses import replace
from typing import Any, AsyncIterable, Awaitable, Callable
from urllib.parse import urlparse

from google import genai
from google.genai import types
from google.genai.errors import APIError as GoogleAPIError
from livekit import rtc
from livekit.agents import (
    APIConnectionError,
    APIStatusError,
    LanguageCode,
    stt,
    utils,
    vad as vad_module,
)
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN, APIConnectOptions, NotGivenOr
from livekit.agents.utils import is_given
from livekit.plugins import elevenlabs, openai
from livekit.plugins.google.beta import GeminiSTT as GoogleGeminiSTT
from livekit.plugins.google.beta.gemini_stt import FINALIZE_TIMEOUT as GEMINI_FINALIZE_TIMEOUT
from livekit.plugins.google.beta.gemini_stt import RecognizeStream as GoogleGeminiRecognizeStream
from livekit.plugins.google.beta.gemini_stt import _is_session_duration_close

from app.core.config import settings
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import is_byok, resolve_credentials
from app.features.litellm.core.provider_registry import (
    normalize_provider,
    strip_catalog_prefix,
)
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
GEMINI_ACTIVITY_FINALIZE_TIMEOUT = 2.0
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
    model = strip_catalog_prefix(request.model, provider).lower()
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
    credential_model: str | None = None,
    credential_capability: str | None = None,
) -> stt.STT:
    """Build a streaming STT when the model has one, else the batch adapter."""

    if uses_streaming_stt(request):
        streaming_stt = _build_streaming_stt(
            request,
            user,
            credential_model=credential_model,
            credential_capability=credential_capability,
        )
        if streaming_stt is not None:
            return streaming_stt
    return stt.StreamAdapter(
        stt=LiteLLMSTT(request=request, user=user, events=events),
        vad=vad,
    )


def _build_streaming_stt(
    request: STTRequest,
    user: User,
    *,
    credential_model: str | None = None,
    credential_capability: str | None = None,
) -> stt.STT | None:
    provider = normalize_provider(request.provider)
    try:
        credentials = resolve_credentials(
            request.provider,
            request.credential_name,
            user,
            model=credential_model or request.model,
            capability=credential_capability or "stt",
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


class _GeminiManualVADSTT(GoogleGeminiSTT):
    """Gemini Live transcription whose turn boundaries come from the caller VAD."""

    def __init__(self, **options: Any) -> None:
        super().__init__(**options)
        # IMPORTANT NOTE: LiveKit only flushes a stream whose STT declares manual
        # flush capability, and that flush is the activity boundary this stream
        # turns into a transcript, so without it the provider's own silence timer
        # decides the turns.
        self._capabilities.manual_flush = True

    def stream(
        self,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> _GeminiManualVADStream:
        opts = self._opts
        if is_given(language):
            opts = replace(opts, language=LanguageCode(language))
        return _GeminiManualVADStream(
            stt=self,
            opts=opts,
            conn_options=conn_options,
            api_key=self._api_key,
            credentials=self._credentials,
            credentials_path=self._credentials_path,
            http_options=self._http_options,
        )


class _GeminiManualVADStream(GoogleGeminiRecognizeStream):
    """Live transcription stream that reports one turn per caller VAD segment.

    The plugin ignores LiveKit's flush, so the provider ends turns on its own
    silence timer; that timer merges a caller's next prompt into the previous
    turn or misses it entirely. Manual activities put the turn boundary on the
    VAD that already gates the pipeline.
    """

    async def _run(self) -> None:
        try:
            client = genai.Client(api_key=self._api_key, http_options=self._http_options)
            finalized = asyncio.Event()
            async with client.aio.live.connect(
                model=self._opts.model, config=_gemini_live_config(self._opts)
            ) as session:
                send_task = asyncio.create_task(self._send_loop(session, finalized))
                receive_task = asyncio.create_task(
                    self._receive_loop(_FinalizedSession(session, finalized))
                )
                tasks = [send_task, receive_task]
                try:
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    # IMPORTANT NOTE: the final transcript lands after the audio
                    # stream ends, so teardown waits briefly for it.
                    if send_task.done() and not receive_task.done():
                        await asyncio.wait([receive_task], timeout=GEMINI_FINALIZE_TIMEOUT)
                finally:
                    await utils.aio.cancel_and_wait(*tasks)
                for task in tasks:
                    if not task.cancelled():
                        task.result()
        # IMPORTANT NOTE: the stream's retry policy only sees LiveKit errors, so
        # provider failures are wrapped the same way as in the plugin's stream.
        except GoogleAPIError as error:
            log = logger.debug if _is_session_duration_close(error) else logger.warning
            log(
                "Gemini STT request failed",
                extra={"error_type": type(error).__name__, "lk.pii.error": str(error)},
            )
            raise APIStatusError(
                message=f"Gemini STT request failed ({type(error).__name__})",
                status_code=getattr(error, "code", -1),
                body=None,
            ) from None
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log = logger.debug if _is_session_duration_close(error) else logger.warning
            log(
                "Gemini STT connection failed",
                extra={"error_type": type(error).__name__, "lk.pii.error": str(error)},
            )
            raise APIConnectionError(
                f"Gemini STT connection failed ({type(error).__name__})"
            ) from None

    async def _send_loop(self, session: Any, finalized: asyncio.Event) -> None:
        await _forward_audio_with_activity(
            self._input_ch,
            session,
            sample_rate=self._opts.sample_rate,
            flush_sentinel=self._FlushSentinel,
            finalized=finalized,
        )
        with contextlib.suppress(Exception):
            await session.send_realtime_input(audio_stream_end=True)


class _FinalizedSession:
    """Session proxy that flags the event once the provider has finalized a turn."""

    def __init__(self, session: Any, finalized: asyncio.Event) -> None:
        self._session = session
        self._finalized = finalized

    def receive(self):
        async def iterate():
            async for message in self._session.receive():
                content = getattr(message, "server_content", None)
                if content is not None and (
                    content.input_transcription is not None
                    or getattr(content, "generation_complete", False)
                    or getattr(content, "turn_complete", False)
                ):
                    self._finalized.set()
                yield message

        return iterate()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)


async def _forward_audio_with_activity(
    frames: AsyncIterable[Any],
    session: Any,
    *,
    sample_rate: int,
    flush_sentinel: type,
    finalized: asyncio.Event,
) -> None:
    """Send audio inside a manual activity that every caller VAD flush closes."""

    in_activity = False
    async for data in frames:
        if isinstance(data, rtc.AudioFrame):
            pcm_data = data.data.tobytes()
            if not pcm_data:
                continue
            if not in_activity:
                await session.send_realtime_input(activity_start=types.ActivityStart())
                in_activity = True
            await session.send_realtime_input(
                audio=types.Blob(data=pcm_data, mime_type=f"audio/pcm;rate={sample_rate}")
            )
        elif isinstance(data, flush_sentinel) and in_activity:
            finalized.clear()
            await session.send_realtime_input(activity_end=types.ActivityEnd())
            in_activity = False
            # IMPORTANT NOTE: the provider drops the finalized transcript of an
            # activity whose successor starts before that transcript arrives, so
            # hold the next activity until this turn closes (or the fallback).
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(finalized.wait(), timeout=GEMINI_ACTIVITY_FINALIZE_TIMEOUT)
    if in_activity:
        with contextlib.suppress(Exception):
            await session.send_realtime_input(activity_end=types.ActivityEnd())


def _gemini_live_config(opts: Any) -> types.LiveConnectConfig:
    """Transcription config with the provider's own VAD turned off."""

    language_codes = opts.language_codes
    if language_codes is None and opts.language:
        language_codes = [str(opts.language)]
    return types.LiveConnectConfig(
        response_modalities=["TEXT"],
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
        ),
        input_audio_transcription=types.AudioTranscriptionConfig(
            language_codes=language_codes or [],
            custom_vocabulary=opts.custom_vocabulary or None,
        ),
    )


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
    return _GeminiManualVADSTT(**options)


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


def build_human_leg_stt_request(
    claims: VoiceJobClaims, agent_settings: dict
) -> STTRequest | None:
    """Resolve the STT request for human-leg transcription, if one exists.

    Pipeline agents keep their configured STT. A realtime agent has no STT
    settings of its own, so its provider's transcription model is derived from
    the realtime credential when supported; otherwise the caller gets no
    human-leg transcript and the recording still works.
    """

    realtime = agent_settings.get("realtime") or {}
    engine = str(agent_settings.get("engineMode") or "").strip().lower()
    if engine == "realtime":
        from .realtime_adapters import normalize_realtime_provider

        provider = normalize_realtime_provider(realtime.get("provider"))
        credential_name = str(realtime.get("credentialName") or "").strip()
        if provider == "openai":
            model = "gpt-4o-mini-transcribe"
        elif provider == "gemini":
            model = GEMINI_STREAMING_STT_MODEL
        else:
            model = ""
        if provider and model and credential_name:
            return STTRequest(
                provider=provider,
                model=model,
                input="",
                credential_name=credential_name,
                ref_type="Agent",
                ref_id=str(claims.flow_id),
                ref_name=str(agent_settings.get("agentName") or ""),
                action="AgentExecution",
            )

    request = build_stt_request(claims, agent_settings)
    if (request.provider or "").strip() and (request.model or "").strip():
        return request
    return None


def human_leg_credential_binding(
    agent_settings: dict,
) -> tuple[str, str] | None:
    """Model and capability authorizing the realtime credential used by human-leg STT."""

    realtime = agent_settings.get("realtime") or {}
    engine = str(agent_settings.get("engineMode") or "").strip().lower()
    if engine != "realtime":
        return None
    from .realtime_adapters import (
        normalize_realtime_model,
        normalize_realtime_provider,
    )

    provider = normalize_realtime_provider(realtime.get("provider"))
    credential_name = str(realtime.get("credentialName") or "").strip()
    model = normalize_realtime_model(provider, realtime.get("model"))
    if provider not in ("openai", "gemini") or not credential_name or not model:
        return None
    return model, "realtime"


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
