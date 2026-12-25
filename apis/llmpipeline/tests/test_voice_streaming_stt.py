"""Streaming STT selection and metering for #373 (S5).

The provider is never called: the factory's credential resolution and the
usage recorder's posting helpers are patched. These cover the model switch,
the batch fallback, the missing-key rejection, and streaming-seconds billing
that must not count the batch path.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_voice_streaming_stt.py -q
"""

from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import pytest
from livekit import rtc
from livekit.agents import metrics, stt
from livekit.plugins import elevenlabs, openai
from livekit.plugins.google.beta import GeminiSTT

from app.features.litellm.core.credentials import CredentialResolution
from voice_agent import stt_adapter, usage
from voice_agent.contracts import ERROR_CODE_CREDENTIALS_UNAVAILABLE
from voice_agent.metadata import VoiceJobClaims
from voice_agent.stt_adapter import (
    STREAMING_STT_MODEL,
    STTConfigurationError,
    build_human_leg_stt_request,
    build_stt,
    build_stt_request,
    build_user,
    is_streaming_adapter,
    uses_streaming_stt,
)
from voice_agent.usage import StreamingSTTUsageRecorder
from .voice_test_helpers import FLOW_ID, voice_claims


def _claims() -> VoiceJobClaims:
    return voice_claims(mode="live")


def _settings(model: str = STREAMING_STT_MODEL, **stt_overrides) -> dict:
    stt_settings = {
        "provider": "elevenlabs",
        "model": model,
        "credentialName": "caller-stt-key",
    }
    stt_settings.update(stt_overrides)
    return {
        "agentName": "Support Agent",
        "stt": stt_settings,
        "ttsVoice": {"language": "en-US"},
    }


def _patch_credentials(monkeypatch, resolved: dict) -> None:
    monkeypatch.setattr(
        stt_adapter,
        "resolve_credentials",
        lambda provider, credential_name, user, **_kwargs: CredentialResolution(
            kwargs=resolved,
            uses_platform_credentials=not credential_name,
            credential_name=credential_name,
        ),
    )


def test_realtime_scribe_model_builds_the_streaming_elevenlabs_adapter(monkeypatch):
    _patch_credentials(
        monkeypatch,
        {"api_key": "eleven-key", "api_base": "https://api.elevenlabs.io/v1"},
    )
    request = build_stt_request(_claims(), _settings())

    assert uses_streaming_stt(request) is True

    adapter = build_stt(
        request=request,
        user=build_user(_claims()),
        vad=object(),
    )

    assert isinstance(adapter, elevenlabs.STT)
    assert adapter.model == STREAMING_STT_MODEL
    # IMPORTANT NOTE: elevenlabs.STT exposes no public accessor for these values.
    options = getattr(adapter, "_opts", None)
    assert options is not None
    assert getattr(options, "api_key", None) == "eleven-key"
    assert getattr(options, "base_url", None) == "https://api.elevenlabs.io/v1"
    assert not getattr(options, "language_code", None)


def test_a_base_url_without_the_api_version_is_completed(monkeypatch):
    _patch_credentials(
        monkeypatch,
        {"api_key": "eleven-key", "api_base": "https://api.elevenlabs.io"},
    )
    request = build_stt_request(_claims(), _settings())

    adapter = build_stt(
        request=request,
        user=build_user(_claims()),
        vad=object(),
    )

    options = getattr(adapter, "_opts", None)
    assert getattr(options, "base_url", None) == "https://api.elevenlabs.io/v1"


def test_every_other_model_keeps_the_batch_stream_adapter():
    settings = _settings(model="scribe_v2", credentialName=None)
    request = build_stt_request(_claims(), settings)

    assert uses_streaming_stt(request) is False

    adapter = build_stt(
        request=request,
        user=build_user(_claims()),
        vad=object(),
    )

    assert isinstance(adapter, stt.StreamAdapter)


def test_the_streaming_model_is_only_selected_for_elevenlabs():
    request = build_stt_request(_claims(), _settings()).model_copy(
        update={"provider": "openai"}
    )

    assert uses_streaming_stt(request) is False


@pytest.mark.parametrize(
    "credentials",
    [
        {"api_key": ""},
        {},
    ],
)
def test_a_missing_streaming_key_is_a_credential_configuration_error(
    monkeypatch, credentials
):
    _patch_credentials(monkeypatch, credentials)
    request = build_stt_request(_claims(), _settings())

    with pytest.raises(STTConfigurationError) as raised:
        build_stt(request=request, user=build_user(_claims()), vad=object())

    assert raised.value.code == ERROR_CODE_CREDENTIALS_UNAVAILABLE


def test_a_failed_credential_lookup_is_a_credential_configuration_error(monkeypatch):
    def fail(*_args, **_kwargs):
        raise RuntimeError("vault is down")

    monkeypatch.setattr(stt_adapter, "resolve_credentials", fail)
    request = build_stt_request(_claims(), _settings())

    with pytest.raises(STTConfigurationError) as raised:
        build_stt(request=request, user=build_user(_claims()), vad=object())

    assert raised.value.code == ERROR_CODE_CREDENTIALS_UNAVAILABLE


def test_streaming_stt_resolves_the_supplied_credential_binding(monkeypatch):
    calls: list[tuple] = []

    def resolve(provider, credential_name, user, *, model=None, capability=None):
        calls.append((provider, credential_name, model, capability))
        if (model, capability) != ("gpt-realtime", "realtime"):
            raise RuntimeError(
                "tenant credential is not authorized for an stt model call"
            )
        return CredentialResolution(
            kwargs={"api_key": "realtime-key"},
            uses_platform_credentials=False,
            credential_name=credential_name,
        )

    monkeypatch.setattr(stt_adapter, "resolve_credentials", resolve)
    request = build_human_leg_stt_request(
        _claims(),
        {
            "engineMode": "realtime",
            "realtime": {
                "provider": "openai",
                "model": "gpt-realtime",
                "credentialName": "cred-openai",
            },
        },
    )

    adapter = build_stt(
        request=request,
        user=build_user(_claims()),
        vad=object(),
        credential_model="gpt-realtime",
        credential_capability="realtime",
    )

    assert calls == [("openai", "cred-openai", "gpt-realtime", "realtime")]
    assert isinstance(adapter, openai.STT)
    assert adapter.model == "gpt-4o-mini-transcribe"


def test_streaming_stt_resolves_a_gemini_realtime_credential_binding(monkeypatch):
    calls: list[tuple] = []

    def resolve(provider, credential_name, user, *, model=None, capability=None):
        calls.append((provider, credential_name, model, capability))
        if (model, capability) != (
            "gemini-2.5-flash-native-audio-preview",
            "realtime",
        ):
            raise RuntimeError(
                "tenant credential is not authorized for an stt model call"
            )
        return CredentialResolution(
            kwargs={"api_key": "gemini-key"},
            uses_platform_credentials=False,
            credential_name=credential_name,
        )

    monkeypatch.setattr(stt_adapter, "resolve_credentials", resolve)
    request = build_human_leg_stt_request(
        _claims(),
        {
            "engineMode": "realtime",
            "realtime": {
                "provider": "googlegemini",
                "model": "gemini/gemini-2.5-flash-native-audio-preview",
                "credentialName": "cred-gemini",
            },
        },
    )

    adapter = build_stt(
        request=request,
        user=build_user(_claims()),
        vad=object(),
        credential_model="gemini-2.5-flash-native-audio-preview",
        credential_capability="realtime",
    )

    assert calls == [
        (
            "gemini",
            "cred-gemini",
            "gemini-2.5-flash-native-audio-preview",
            "realtime",
        )
    ]
    assert isinstance(adapter, GeminiSTT)
    assert adapter.model == "gemini-3.5-transcribe-live"


def test_without_a_credential_binding_stt_resolves_the_request_model_and_stt(
    monkeypatch,
):
    calls: list[tuple] = []

    def resolve(provider, credential_name, user, *, model=None, capability=None):
        calls.append((provider, credential_name, model, capability))
        return CredentialResolution(
            kwargs={"api_key": "eleven-key"},
            uses_platform_credentials=False,
            credential_name=credential_name,
        )

    monkeypatch.setattr(stt_adapter, "resolve_credentials", resolve)
    request = build_stt_request(_claims(), _settings())

    build_stt(request=request, user=build_user(_claims()), vad=object())

    assert calls == [
        ("elevenlabs", "caller-stt-key", "scribe_v2_realtime", "stt")
    ]


def _stt_metrics(*, streamed: bool, audio_duration: float) -> metrics.STTMetrics:
    return metrics.STTMetrics(
        label="elevenlabs",
        request_id="request-1",
        timestamp=1.0,
        duration=0.0,
        audio_duration=audio_duration,
        streamed=streamed,
    )


def test_streamed_seconds_are_posted_as_one_platform_credit_entry(monkeypatch):
    posted: list[tuple] = []
    monkeypatch.setattr(
        usage,
        "post_credit_usage",
        lambda *args: posted.append(args),
    )
    settings = _settings(credentialName=None)
    request = build_stt_request(_claims(), settings)
    recorder = StreamingSTTUsageRecorder(_claims(), request)

    recorder.on_metrics_collected(_stt_metrics(streamed=True, audio_duration=1.5))
    recorder.on_metrics_collected(_stt_metrics(streamed=True, audio_duration=2.25))
    recorder.on_metrics_collected(_stt_metrics(streamed=False, audio_duration=9.0))
    asyncio.run(recorder.flush())
    asyncio.run(recorder.flush())

    [call] = posted
    assert call[0] is request
    assert call[1] == "elevenlabs"
    assert call[2] == "service"
    assert call[3] == 3.75
    assert call[4] == "worker-token"
    assert call[5] == "space-1"


def test_byok_streamed_seconds_post_one_usage_entry(monkeypatch):
    posted: list[tuple] = []
    monkeypatch.setattr(
        usage,
        "post_byok_usage",
        lambda provider, entries, token: posted.append((provider, entries, token)),
    )
    request = build_stt_request(_claims(), _settings())
    recorder = StreamingSTTUsageRecorder(_claims(), request)

    recorder.on_metrics_collected(_stt_metrics(streamed=True, audio_duration=4.0))
    asyncio.run(recorder.flush())

    [call] = posted
    provider, entries, token = call
    assert provider == "elevenlabs"
    assert token == "worker-token"
    [entry] = entries
    assert entry["ServiceType"] == "ElevenLabsScribeV2Realtime"
    assert entry["ConsumedUnit"] == 4.0
    assert entry["UnitType"] == "Seconds"
    assert entry["CredentialName"] == "caller-stt-key"
    assert entry["RefId"] == str(FLOW_ID)
    assert entry["RefName"] == "Support Agent"
    assert entry["TriggeredByAgent"] == "Support Agent"


def test_a_posting_failure_does_not_escape_the_flush(monkeypatch):
    def fail(*_args, **_kwargs):
        raise RuntimeError("billing is down")

    monkeypatch.setattr(usage, "post_credit_usage", fail)
    settings = _settings(credentialName=None)
    recorder = StreamingSTTUsageRecorder(
        _claims(), build_stt_request(_claims(), settings)
    )

    recorder.on_metrics_collected(_stt_metrics(streamed=True, audio_duration=1.0))
    asyncio.run(recorder.flush())


def _openai_settings(model: str = "gpt-4o-mini-transcribe", **stt_overrides) -> dict:
    return _settings(
        model=model,
        **{"provider": "openai", "credentialName": "my-openai", **stt_overrides},
    )


@pytest.mark.parametrize(
    "model",
    [
        "gpt-4o-mini-transcribe",
        "gpt-4o-transcribe",
        "GPT-4o-Mini-Transcribe",
        "gpt-4o-mini-transcribe-2025-12-15",
    ],
)
def test_the_callers_own_openai_gpt_4o_transcribe_key_streams(model):
    request = build_stt_request(_claims(), _openai_settings(model=model))

    assert uses_streaming_stt(request) is True


@pytest.mark.parametrize(
    "model",
    ["whisper-1", "gpt-4o-transcribe-diarize", "gpt-4o-mini-tts", "scribe_v2_realtime"],
)
def test_other_openai_models_keep_the_batch_path(model):
    request = build_stt_request(_claims(), _openai_settings(model=model))

    assert uses_streaming_stt(request) is False


@pytest.mark.parametrize("credential_name", [None, "", "   "])
def test_openai_without_the_callers_own_key_keeps_the_batch_path(credential_name):
    request = build_stt_request(
        _claims(), _openai_settings(credentialName=credential_name)
    )

    assert uses_streaming_stt(request) is False


def test_openai_gpt_4o_transcribe_builds_the_realtime_adapter_with_detected_language(
    monkeypatch,
):
    _patch_credentials(monkeypatch, {"api_key": "openai-key"})
    request = build_stt_request(_claims(), _openai_settings())

    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    assert isinstance(adapter, openai.STT)
    assert adapter.model == "gpt-4o-mini-transcribe"
    assert adapter.provider == "api.openai.com"
    assert adapter.capabilities.streaming is True
    assert adapter.capabilities.interim_results is True
    # IMPORTANT NOTE: openai.STT exposes no public accessor for these values.
    options = getattr(adapter, "_opts", None)
    assert options is not None
    assert getattr(options, "detect_language", None) is True
    assert getattr(options, "languages", None) == []
    assert getattr(adapter, "_client").api_key == "openai-key"


def test_openai_realtime_adapter_transcribes_in_the_requested_language(monkeypatch):
    _patch_credentials(monkeypatch, {"api_key": "openai-key"})
    request = build_stt_request(_claims(), _openai_settings()).model_copy(
        update={"language": "hi"}
    )

    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    options = getattr(adapter, "_opts", None)
    assert getattr(options, "detect_language", None) is False
    assert getattr(options, "languages", None) == ["hi"]


def test_openai_realtime_adapter_uses_the_vault_api_base_on_the_openai_host(
    monkeypatch,
):
    _patch_credentials(
        monkeypatch,
        {"api_key": "openai-key", "api_base": "https://api.openai.com/v1/"},
    )
    request = build_stt_request(_claims(), _openai_settings())

    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    assert isinstance(adapter, openai.STT)
    assert str(getattr(adapter, "_client").base_url) == "https://api.openai.com/v1/"


def test_a_custom_openai_api_base_keeps_the_batch_path(monkeypatch):
    _patch_credentials(
        monkeypatch,
        {"api_key": "gateway-key", "api_base": "https://gateway.example.com/v1"},
    )
    request = build_stt_request(_claims(), _openai_settings())

    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    assert isinstance(adapter, stt.StreamAdapter)
    assert is_streaming_adapter(adapter) is False


def test_a_missing_openai_key_is_a_credential_configuration_error(monkeypatch):
    _patch_credentials(monkeypatch, {})
    request = build_stt_request(_claims(), _openai_settings())

    with pytest.raises(STTConfigurationError) as raised:
        build_stt(request=request, user=build_user(_claims()), vad=object())

    assert raised.value.code == ERROR_CODE_CREDENTIALS_UNAVAILABLE
    assert "OpenAI" in str(raised.value)


def test_the_built_adapter_decides_whether_the_call_streams(monkeypatch):
    _patch_credentials(monkeypatch, {"api_key": "key"})
    user = build_user(_claims())

    openai_stt = build_stt(
        request=build_stt_request(_claims(), _openai_settings()),
        user=user,
        vad=object(),
    )
    eleven_stt = build_stt(
        request=build_stt_request(_claims(), _settings()),
        user=user,
        vad=object(),
    )
    batch_stt = build_stt(
        request=build_stt_request(_claims(), _settings(model="scribe_v2")),
        user=user,
        vad=object(),
    )

    assert is_streaming_adapter(openai_stt) is True
    assert is_streaming_adapter(eleven_stt) is True
    assert is_streaming_adapter(batch_stt) is False
    assert is_streaming_adapter(object()) is False


def test_openai_streamed_seconds_without_a_credit_service_post_nothing(monkeypatch):
    posted: list[tuple] = []
    monkeypatch.setattr(
        usage, "post_byok_usage", lambda *args: posted.append(args)
    )
    recorder = StreamingSTTUsageRecorder(
        _claims(), build_stt_request(_claims(), _openai_settings())
    )

    recorder.on_metrics_collected(_stt_metrics(streamed=True, audio_duration=4.0))
    asyncio.run(recorder.flush())
    asyncio.run(recorder.flush())

    assert posted == []
    assert recorder._audio_seconds == 0.0


def _gemini_settings(model: str = "gemini-3.5-transcribe", **stt_overrides) -> dict:
    return _settings(
        model=model,
        **{"provider": "googlegemini", "credentialName": None, **stt_overrides},
    )


@pytest.mark.parametrize(
    "model",
    [
        "gemini-3.5-transcribe",
        "gemini-3.5-transcribe-live",
        "gemini/gemini-3.5-transcribe",
        "gemini/gemini-3.5-transcribe-live",
        "googlegemini/gemini-3.5-transcribe-live",
        "googleai/gemini-3.5-transcribe",
        "GEMINI-3.5-TRANSCRIBE",
    ],
)
def test_gemini_transcribe_models_stream(model):
    request = build_stt_request(_claims(), _gemini_settings(model=model))

    assert uses_streaming_stt(request) is True


@pytest.mark.parametrize(
    "model", ["gemini-3-pro-preview", "gemini-3.8-flash-tts", "scribe_v2_realtime"]
)
def test_other_gemini_models_keep_the_batch_path(model):
    request = build_stt_request(_claims(), _gemini_settings(model=model))

    assert uses_streaming_stt(request) is False


def test_gemini_streaming_builds_the_live_transcription_adapter(monkeypatch):
    _patch_credentials(
        monkeypatch,
        {"api_key": "gemini-key", "api_base": "https://generativelanguage.googleapis.com/v1beta"},
    )
    request = build_stt_request(_claims(), _gemini_settings())

    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    assert isinstance(adapter, GeminiSTT)
    assert adapter.model == "gemini-3.5-transcribe-live"
    assert adapter.capabilities.streaming is True
    assert adapter.capabilities.interim_results is True
    assert adapter._opts.language == "en-US"
    assert adapter._opts.language_codes == []
    # IMPORTANT NOTE: the client appends /v1beta itself; the vault base carries it.
    assert adapter._http_options == {
        "base_url": "https://generativelanguage.googleapis.com",
        "api_version": "v1beta",
    }


def test_gemini_streaming_pins_the_live_api_version(monkeypatch):
    _patch_credentials(monkeypatch, {"api_key": "gemini-key"})
    request = build_stt_request(_claims(), _gemini_settings())

    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    assert adapter._http_options["api_version"] == "v1beta"
    assert urlparse(adapter._http_options["base_url"]).hostname == "generativelanguage.googleapis.com"


def test_gemini_streaming_transcribes_in_the_requested_language(monkeypatch):
    _patch_credentials(monkeypatch, {"api_key": "gemini-key"})
    request = build_stt_request(_claims(), _gemini_settings()).model_copy(
        update={"language": "hi-IN"}
    )

    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    assert adapter._opts.language == "hi-IN"
    assert adapter._opts.language_codes is None


def test_a_missing_gemini_key_is_a_credential_configuration_error(monkeypatch):
    _patch_credentials(monkeypatch, {})
    request = build_stt_request(_claims(), _gemini_settings())

    with pytest.raises(STTConfigurationError) as raised:
        build_stt(request=request, user=build_user(_claims()), vad=object())

    assert raised.value.code == ERROR_CODE_CREDENTIALS_UNAVAILABLE
    assert "Google Gemini" in str(raised.value)


def test_gemini_streaming_is_a_streaming_adapter(monkeypatch):
    _patch_credentials(monkeypatch, {"api_key": "gemini-key"})
    request = build_stt_request(_claims(), _gemini_settings())

    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    assert is_streaming_adapter(adapter) is True


def test_gemini_streaming_leaves_turn_ends_to_the_caller_vad(monkeypatch):
    _patch_credentials(monkeypatch, {"api_key": "gemini-key"})
    request = build_stt_request(_claims(), _gemini_settings())
    adapter = build_stt(request=request, user=build_user(_claims()), vad=object())

    assert isinstance(adapter, stt_adapter._GeminiManualVADSTT)
    config = stt_adapter._gemini_live_config(adapter._opts)

    assert config.response_modalities == ["TEXT"]
    assert config.realtime_input_config.automatic_activity_detection.disabled is True
    assert config.input_audio_transcription.language_codes == []
    assert adapter.capabilities.manual_flush is True


class _FakeSession:
    def __init__(self, finalized: asyncio.Event | None = None) -> None:
        self.calls: list[dict] = []
        self._finalized = finalized

    async def send_realtime_input(self, **kwargs) -> None:
        self.calls.append(kwargs)
        if self._finalized is not None and "activity_end" in kwargs:
            self._finalized.set()


class _FakeFrames:
    def __init__(self, items: list) -> None:
        self._items = items

    def __aiter__(self):
        async def iterate():
            for item in self._items:
                yield item

        return iterate()


class _FakeFlush:
    pass


def test_gemini_streaming_splits_turns_at_each_vad_flush():
    frame = rtc.AudioFrame.create(16000, 1, 320)
    finalized = asyncio.Event()
    session = _FakeSession(finalized)

    asyncio.run(
        stt_adapter._forward_audio_with_activity(
            _FakeFrames([frame, _FakeFlush(), frame, _FakeFlush()]),
            session,
            sample_rate=16000,
            flush_sentinel=_FakeFlush,
            finalized=finalized,
        )
    )

    assert [next(iter(call)) for call in session.calls] == [
        "activity_start",
        "audio",
        "activity_end",
        "activity_start",
        "audio",
        "activity_end",
    ]
    assert session.calls[1]["audio"].mime_type == "audio/pcm;rate=16000"


def test_gemini_streaming_holds_the_next_activity_until_the_final_arrives():
    frame = rtc.AudioFrame.create(16000, 1, 320)
    finalized = asyncio.Event()
    session = _FakeSession()

    def kinds():
        return [next(iter(call)) for call in session.calls]

    async def run():
        task = asyncio.create_task(
            stt_adapter._forward_audio_with_activity(
                _FakeFrames([frame, _FakeFlush(), frame]),
                session,
                sample_rate=16000,
                flush_sentinel=_FakeFlush,
                finalized=finalized,
            )
        )
        await asyncio.sleep(0.01)

        assert kinds() == ["activity_start", "audio", "activity_end"]

        finalized.set()
        await task

    asyncio.run(run())

    assert kinds() == [
        "activity_start",
        "audio",
        "activity_end",
        "activity_start",
        "audio",
        "activity_end",
    ]
