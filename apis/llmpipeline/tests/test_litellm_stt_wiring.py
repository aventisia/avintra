"""LiteLLM STT provider normalization tests.

The LiteLLM transport is stubbed: no network, no provider credentials, and no
vault call. Voice settings store the provider as ``googlegemini``; the provider
must reach LiteLLM as ``gemini``.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_litellm_stt_wiring.py -q
"""
from __future__ import annotations

import asyncio
import base64
import io
import uuid
import wave
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.features.auth.authenticated_user import User
from app.features.elevenlabs_provider import sdk as elevenlabs_sdk
from app.features.elevenlabs_provider.sdk import ElevenLabsCallError
from app.features.litellm.core import litellm_service as litellm_service_module
from app.features.litellm.core.litellm_service import litellm_service
from app.features.litellm.core.schemas import STTRequest
from app.features.litellm.stt import litellm_stt_provider
from app.features.litellm.stt.litellm_stt_provider import LiteLLMSTTProvider
from app.utils.errors import short_provider_reason

SAMPLE_RATE = 16000


def _user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="stt-tester",
        email="stt-tester@example.com",
        roles=["User"],
        tenant_id=uuid.uuid4(),
    )


def _wav_data_uri() -> str:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(b"\x00\x00" * SAMPLE_RATE)
    return "data:audio/wav;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def test_wav_duration_is_read_without_ffmpeg(monkeypatch):
    def _fail(*args, **kwargs):
        raise AssertionError("WAV duration must not go through pydub")

    monkeypatch.setattr(litellm_stt_provider.AudioSegment, "from_file", _fail)

    assert litellm_stt_provider._audio_duration_seconds(_wav_data_uri()) == 1.0


def test_googlegemini_alias_is_normalized_for_gemini_stt(monkeypatch):
    captured: dict = {}

    class _Transcript:
        text = "hello there"

    async def _transcribe(provider, model, **kwargs):
        captured.update({"provider": provider, "model": model})
        return _Transcript()

    monkeypatch.setattr(litellm_service, "transcribe", _transcribe)
    monkeypatch.setattr(litellm_stt_provider, "file_to_base64", lambda _: _wav_data_uri())
    monkeypatch.setattr(litellm_stt_provider, "_audio_duration_seconds", lambda _: 1.0)
    monkeypatch.setattr(
        litellm_stt_provider,
        "resolve_credential_name",
        lambda name, user: name,
    )

    request = STTRequest(
        provider="googlegemini",
        model="gemini/gemini-3.5-transcribe",
        input="audio.wav",
        language="en",
        credential_name="gemini-key",
    )
    response = asyncio.run(LiteLLMSTTProvider().transcribe(request, _user()))

    assert response.output == "hello there"
    assert response.provider == "gemini"
    assert captured == {
        "provider": "gemini",
        "model": "gemini/gemini-3.5-transcribe",
    }


def _recording_data_uri(mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(b"recorded-audio" * 20).decode("ascii")


def _stub_platform_stt(monkeypatch, captured: dict | None = None):
    class _Transcript:
        text = "hello there"

    async def _transcribe(provider, model, **kwargs):
        if captured is not None:
            captured.update(kwargs)
        return _Transcript()

    monkeypatch.setattr(litellm_service, "transcribe", _transcribe)
    monkeypatch.setattr(LiteLLMSTTProvider, "_check_platform_credits", lambda *args: None)


def _platform_request(mime: str) -> STTRequest:
    return STTRequest(provider="elevenlabs", model="scribe_v2", input=_recording_data_uri(mime))


def test_recording_format_reaches_the_provider(monkeypatch):
    captured: dict = {}
    _stub_platform_stt(monkeypatch, captured)
    monkeypatch.setattr(litellm_stt_provider, "_audio_duration_seconds", lambda _: 1.0)
    monkeypatch.setattr(litellm_stt_provider, "post_credit_usage", lambda *args, **kwargs: None)

    for mime, filename, content_type in [
        ("audio/webm;codecs=opus", "audio.webm", "audio/webm"),
        ("audio/ogg;codecs=opus", "audio.ogg", "audio/ogg"),
        ("audio/mp4", "audio.mp4", "audio/mp4"),
    ]:
        asyncio.run(LiteLLMSTTProvider().transcribe(_platform_request(mime), _user()))
        assert (captured["filename"], captured["content_type"]) == (filename, content_type)


def test_transcript_survives_when_duration_cannot_be_measured(monkeypatch):
    _stub_platform_stt(monkeypatch)

    def _no_ffmpeg(*args, **kwargs):
        raise FileNotFoundError("ffmpeg")

    def _usage_must_not_post(*args, **kwargs):
        raise AssertionError("usage must not be recorded without a measured duration")

    monkeypatch.setattr(litellm_stt_provider.AudioSegment, "from_file", _no_ffmpeg)
    monkeypatch.setattr(litellm_stt_provider, "post_credit_usage", _usage_must_not_post)
    monkeypatch.setattr(litellm_stt_provider, "post_byok_usage", _usage_must_not_post)

    response = asyncio.run(LiteLLMSTTProvider().transcribe(_platform_request("audio/webm"), _user()))

    assert response.output == "hello there"
    assert response.duration_seconds is None


def test_provider_reason_is_short_and_free_of_key_text():
    reason = short_provider_reason(
        Exception("Incorrect API key provided: sk-abc123def456. " + "x" * 400)  # gitleaks:allow
    )

    assert "sk-abc123def456" not in reason
    assert len(reason) <= 200
    assert "sk_short1" not in short_provider_reason(Exception("bad key sk_short1"))


def _elevenlabs_failure(monkeypatch, status_code: int):
    async def _fail(*args, **kwargs):
        raise ElevenLabsCallError("invalid key sk-secret-value-123", status_code)

    async def _must_not_call_litellm(**kwargs):
        raise AssertionError("LiteLLM must not serve ElevenLabs speech")

    monkeypatch.setattr(elevenlabs_sdk, "transcribe", _fail)
    monkeypatch.setattr(litellm_service_module.litellm, "atranscription", _must_not_call_litellm)
    monkeypatch.setattr(
        litellm_service_module,
        "resolve_credentials",
        lambda *args, **kwargs: SimpleNamespace(kwargs={"api_key": "sk-secret-value-123"}),
    )


def _transcribe_failure(credential_name):
    with pytest.raises(HTTPException) as raised:
        asyncio.run(
            litellm_service.transcribe(
                "elevenlabs",
                "scribe_v2",
                file=b"audio",
                filename="audio.webm",
                content_type="audio/webm",
                credential_name=credential_name,
                user=_user(),
            )
        )
    return raised.value


def test_rejected_platform_key_reports_the_platform_model_unavailable(monkeypatch):
    _elevenlabs_failure(monkeypatch, 401)

    error = _transcribe_failure(credential_name=None)

    assert error.status_code == 503
    assert error.detail == "The platform speech model is unavailable."


def test_rejected_customer_key_reports_a_clean_provider_reason(monkeypatch):
    _elevenlabs_failure(monkeypatch, 401)

    error = _transcribe_failure(credential_name="customer-key")

    assert error.status_code == 502
    assert "invalid key [hidden]" in error.detail
    assert "sk-secret" not in error.detail


def test_elevenlabs_transcribe_uses_the_sdk_not_litellm(monkeypatch):
    captured: dict = {}

    class _Transcript:
        text = "hello there"

    async def _transcribe(credentials, model, file, language):
        captured.update(
            {
                "credentials": credentials,
                "model": model,
                "file": file,
                "language": language,
            }
        )
        return _Transcript()

    async def _must_not_call_litellm(**kwargs):
        raise AssertionError("LiteLLM must not serve ElevenLabs speech")

    monkeypatch.setattr(elevenlabs_sdk, "transcribe", _transcribe)
    monkeypatch.setattr(litellm_service_module.litellm, "atranscription", _must_not_call_litellm)
    monkeypatch.setattr(
        litellm_service_module,
        "resolve_credentials",
        lambda *args, **kwargs: SimpleNamespace(
            kwargs={"api_key": "el-key", "api_base": "https://api.elevenlabs.io/v1"}
        ),
    )

    result = asyncio.run(
        litellm_service.transcribe(
            "elevenlabs",
            "scribe_v2",
            file=b"wav",
            filename="recording.wav",
            content_type="audio/wav",
            language="en",
            credential_name="my-key",
            user=_user(),
        )
    )

    assert result.text == "hello there"
    assert captured == {
        "credentials": {"api_key": "el-key", "api_base": "https://api.elevenlabs.io/v1"},
        "model": "scribe_v2",
        "file": ("recording.wav", b"wav", "audio/wav"),
        "language": "en",
    }


def test_elevenlabs_transcribe_strips_the_catalog_prefix(monkeypatch):
    captured: dict = {}

    class _Transcript:
        text = "hello there"

    async def _transcribe(credentials, model, file, language):
        captured["model"] = model
        return _Transcript()

    monkeypatch.setattr(elevenlabs_sdk, "transcribe", _transcribe)
    monkeypatch.setattr(
        litellm_service_module,
        "resolve_credentials",
        lambda *args, **kwargs: SimpleNamespace(
            kwargs={"api_key": "el-key", "api_base": "https://api.elevenlabs.io/v1"}
        ),
    )

    result = asyncio.run(
        litellm_service.transcribe(
            "elevenlabs",
            "elevenlabs/scribe_v2",
            file=b"wav",
            filename="recording.wav",
            content_type="audio/wav",
            language="en",
            credential_name="my-key",
            user=_user(),
        )
    )

    assert result.text == "hello there"
    assert captured["model"] == "scribe_v2"


def test_input_is_fetched_once_so_the_billed_audio_is_the_transcribed_audio(monkeypatch):
    _stub_platform_stt(monkeypatch)
    fetched: list[str] = []
    real_file_to_base64 = litellm_stt_provider.file_to_base64

    def _counting_fetch(value):
        fetched.append(value)
        return real_file_to_base64(value)

    monkeypatch.setattr(litellm_stt_provider, "file_to_base64", _counting_fetch)
    monkeypatch.setattr(litellm_stt_provider, "_audio_duration_seconds", lambda _: 1.0)
    monkeypatch.setattr(litellm_stt_provider, "post_credit_usage", lambda *args, **kwargs: None)

    asyncio.run(LiteLLMSTTProvider().transcribe(_platform_request("audio/webm"), _user()))

    assert len(fetched) == 1
