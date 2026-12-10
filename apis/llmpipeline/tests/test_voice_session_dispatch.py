"""Speech-to-text billing, usage retries and session starts."""

from __future__ import annotations

import asyncio
import base64
import io
import threading
import uuid
import wave
from types import SimpleNamespace

from app.features.auth.authenticated_user import User
from app.features.litellm.core.litellm_service import litellm_service
from app.features.litellm.core.schemas import STTRequest
from app.features.litellm.core import background_usage
from app.features.litellm.stt import litellm_stt_provider
from app.features.litellm.stt.litellm_stt_provider import LiteLLMSTTProvider
from livekit.agents import metrics
from voice_agent import usage
from voice_agent.usage import RealtimeUsageRecorder, StreamingSTTUsageRecorder

from .voice_test_helpers import voice_claims


def _user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="stt-tester",
        roles=["User"],
        tenant_id=uuid.uuid4(),
        access_token="worker-token",
    )


def _wav_data_uri() -> str:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 16000)
    return "data:audio/wav;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _platform_stt(monkeypatch, *, check_credits, post_usage):
    async def transcribe(provider, model, **kwargs):
        return SimpleNamespace(text="hello")

    monkeypatch.setattr(litellm_service, "transcribe", transcribe)
    monkeypatch.setattr(litellm_stt_provider, "validate_provider", lambda *a: None)
    monkeypatch.setattr(litellm_stt_provider, "validate_model", lambda *a: None)
    monkeypatch.setattr(litellm_stt_provider, "check_sufficient_credits", check_credits)
    monkeypatch.setattr(litellm_stt_provider, "post_credit_usage", post_usage)
    return STTRequest(provider="openai", model="whisper-1", input=_wav_data_uri())


def test_stt_checks_credits_once_per_call_off_the_event_loop(monkeypatch):
    checks: list[int] = []
    request = _platform_stt(
        monkeypatch,
        check_credits=lambda *a: checks.append(threading.get_ident()),
        post_usage=lambda *a: None,
    )
    provider = LiteLLMSTTProvider()

    async def run():
        for _ in range(3):
            await provider.transcribe(request.model_copy(), _user())
        await asyncio.gather(*background_usage._USAGE_POSTS)

    asyncio.run(run())

    assert checks and len(checks) == 1
    assert checks[0] != threading.get_ident()


def test_stt_returns_the_transcript_before_usage_is_posted(monkeypatch):
    release = threading.Event()
    posted: list[float] = []

    def slow_post(request, provider, kind, seconds, token, space_id):
        release.wait(5)
        posted.append(seconds)

    request = _platform_stt(monkeypatch, check_credits=lambda *a: None, post_usage=slow_post)
    provider = LiteLLMSTTProvider()

    async def run():
        response = await provider.transcribe(request, _user())
        assert response.output == "hello"
        assert posted == []
        release.set()
        await asyncio.gather(*background_usage._USAGE_POSTS)

    asyncio.run(run())

    assert posted == [1.0]


def _realtime_settings() -> dict:
    return {
        "agentName": "Support Agent",
        "realtime": {"provider": "openai", "model": "gpt-realtime", "credentialName": "voice-key"},
    }


def _realtime_metrics(*, text: int, audio: int) -> metrics.RealtimeModelMetrics:
    return metrics.RealtimeModelMetrics(
        request_id="response-1",
        timestamp=1.0,
        input_token_details=metrics.RealtimeModelMetrics.InputTokenDetails(
            text_tokens=text, audio_tokens=audio
        ),
        output_token_details=metrics.RealtimeModelMetrics.OutputTokenDetails(
            text_tokens=text, audio_tokens=audio
        ),
    )


def _byok_manager(outcomes: list):
    calls: list[list[dict]] = []

    class Manager:
        def post_byok_usage(self, *, task, request, jwt):
            calls.append(request)
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    return calls, Manager


def test_realtime_byok_usage_counts_text_and_audio_tokens(monkeypatch):
    calls, manager = _byok_manager([None])
    monkeypatch.setattr(usage, "ByokUsageManager", manager)
    recorder = RealtimeUsageRecorder(voice_claims(), _realtime_settings())

    recorder.on_metrics_collected(_realtime_metrics(text=7, audio=20))
    asyncio.run(recorder.flush())

    [[entry]] = calls
    assert entry["UnitType"] == "Tokens"
    assert entry["ConsumedUnit"] == 54


def test_failed_realtime_usage_post_is_retried_with_the_next_flush(monkeypatch):
    calls, manager = _byok_manager([RuntimeError("accounts api is down"), False, None, None])
    monkeypatch.setattr(usage, "ByokUsageManager", manager)
    recorder = RealtimeUsageRecorder(voice_claims(), _realtime_settings())

    recorder.on_metrics_collected(_realtime_metrics(text=0, audio=5))
    asyncio.run(recorder.flush())
    recorder.on_metrics_collected(_realtime_metrics(text=0, audio=10))
    asyncio.run(recorder.flush())
    asyncio.run(recorder.flush())
    asyncio.run(recorder.flush())

    assert [entries[0]["ConsumedUnit"] for entries in calls] == [10, 30, 30]


def test_failed_streaming_stt_usage_post_is_retried_with_the_next_flush(monkeypatch):
    outcomes: list = [RuntimeError("billing is down"), None]
    posted: list[float] = []

    def post(request, provider, kind, seconds, token, space_id):
        posted.append(seconds)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome

    monkeypatch.setattr(usage, "post_credit_usage", post)
    request = STTRequest(provider="elevenlabs", model="scribe_v2_realtime", input="")
    recorder = StreamingSTTUsageRecorder(voice_claims(), request)

    def streamed(seconds: float) -> metrics.STTMetrics:
        return metrics.STTMetrics(
            label="elevenlabs",
            request_id="stt-1",
            timestamp=1.0,
            duration=0.0,
            audio_duration=seconds,
            streamed=True,
        )

    recorder.on_metrics_collected(streamed(1.5))
    asyncio.run(recorder.flush())
    recorder.on_metrics_collected(streamed(2.0))
    asyncio.run(recorder.flush())
    asyncio.run(recorder.flush())

    assert posted == [1.5, 3.5]
