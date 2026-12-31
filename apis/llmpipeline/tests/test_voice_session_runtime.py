"""Session runtime: terminal status ordering and finishing behavior."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.features.redaction import RedactionPolicy
from voice_agent import session_runtime
from voice_agent.consent.service import ConsentOutcome
from voice_agent.events import VoiceSessionEvents
from voice_agent.metadata import VoiceJobClaims
from voice_agent.session_runtime import VoiceSession, _consent_gate_for, _finish
from voice_agent.usage import RealtimeCallTokens


def _claims() -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=str(uuid4()),
        flow_id=str(uuid4()),
        tenant_id=str(uuid4()),
        user_id=str(uuid4()),
        conversation_id=str(uuid4()),
        mode="live",
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
        username="voice-tester",
        email="voice-tester@example.com",
    )


class _FakeConsent:
    awaiting = True
    purposes: list[str] = []

    async def decide(self, _transcript: str) -> ConsentOutcome:
        self.awaiting = False
        return ConsentOutcome(granted=["audio"])

    async def expire_pending(self) -> list[str]:
        self.awaiting = False
        return ["audio"]

    def begin_withdrawal(self, _transcript: str) -> bool:
        return False


def _pipeline_session(**agent_settings) -> VoiceSession:
    session = VoiceSession(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={"preemptiveGeneration": True, **agent_settings},
        started_at=0.0,
        events=VoiceSessionEvents("c", publish=lambda _payload: None),
        lifecycle=SimpleNamespace(),
        caller_identity="caller",
    )
    session.agent_session = SimpleNamespace(
        options=SimpleNamespace(
            preemptive_generation={"enabled": False, "preemptive_tts": False}
        ),
        say=lambda *_args, **_kwargs: None,
    )
    return session


def _preemptive(session: VoiceSession) -> dict:
    return session.agent_session.options.preemptive_generation


def test_a_consent_answer_turns_preemptive_generation_back_on():
    session = _pipeline_session()
    session.consent_resolution_task = SimpleNamespace()
    gate = _consent_gate_for(session, _FakeConsent())

    asyncio.run(gate.handle_turn("yes"))

    assert _preemptive(session) == {"enabled": True, "preemptive_tts": True}


def test_an_expired_consent_turns_preemptive_generation_back_on(monkeypatch):
    monkeypatch.setattr(session_runtime.settings, "VOICE_CONSENT_TIMEOUT_SECONDS", 0)
    monkeypatch.setattr(session_runtime, "CONSENT_REASK_GRACE_SECONDS", 0)
    session = _pipeline_session()
    session.consent = _FakeConsent()
    session.consent_gate = _consent_gate_for(session, session.consent)

    asyncio.run(session._consent_timeout())

    assert _preemptive(session) == {"enabled": True, "preemptive_tts": True}


@pytest.mark.parametrize("preemptive", [False, None])
def test_consent_never_turns_on_preemptive_generation_the_agent_left_off(preemptive):
    session = _pipeline_session(preemptiveGeneration=preemptive)
    session.consent_resolution_task = SimpleNamespace()
    gate = _consent_gate_for(session, _FakeConsent())

    asyncio.run(gate.handle_turn("yes"))

    assert _preemptive(session) == {"enabled": False, "preemptive_tts": False}


def _teardown_session(monkeypatch, tmp_path, calls: list[str], **overrides):
    def record(name: str):
        async def call(*_args, **_kwargs):
            calls.append(name)
            return True

        return call

    path = tmp_path / "call.ogg"
    path.write_bytes(b"ogg")
    monkeypatch.setattr(session_runtime, "upload_raw_recording", record("upload"))
    monkeypatch.setattr(session_runtime, "finalize_recording", record("finalize"))
    monkeypatch.setattr(
        session_runtime, "write_recording_status", lambda *_a, **_k: None
    )
    fields = dict(
        ctx=SimpleNamespace(delete_room=record("delete_room")),
        room_deleted=False,
        claims=_claims(),
        agent_settings={},
        recording=SimpleNamespace(path=path, started_at=None, stop=record("stop")),
        recording_uncertain=False,
        recording_withdrawn=False,
        recording_status_task=None,
        introduction_task=None,
        consent_turn=None,
        consent_timeout=None,
        consent=None,
        consent_resolution_task=None,
        redaction_policy=RedactionPolicy(),
        lifecycle=SimpleNamespace(
            finish=record("lifecycle"), record_end=record("record_end")
        ),
        realtime_tokens=RealtimeCallTokens(),
        events=SimpleNamespace(close=lambda *_a, **_k: None, aclose=record("events")),
        agent_session=SimpleNamespace(aclose=record("agent_session")),
        pipeline_bridge=SimpleNamespace(aclose=record("bridge")),
        knowledge_prefetcher=None,
        realtime_transcript=None,
        realtime_usage=None,
        stt_usage=SimpleNamespace(flush=record("stt_usage")),
        failed=False,
        close_reason="participant_disconnected",
        close_failed=False,
        close_code=None,
    )
    fields.update(overrides)
    return SimpleNamespace(**fields)


async def _raise(*_args, **_kwargs):
    raise RuntimeError("provider socket closed")


def test_a_failing_provider_close_still_saves_the_recording_and_removes_the_room(
    monkeypatch, tmp_path
):
    calls: list[str] = []
    session = _teardown_session(
        monkeypatch,
        tmp_path,
        calls,
        agent_session=SimpleNamespace(aclose=_raise),
        pipeline_bridge=SimpleNamespace(aclose=_raise),
    )

    asyncio.run(_finish(session))

    assert "lifecycle" in calls
    assert "stt_usage" in calls
    assert calls.index("stop") < calls.index("upload") < calls.index("finalize")
    assert "delete_room" in calls


def test_a_failed_status_write_still_publishes_close_and_deletes_the_room(
    monkeypatch, tmp_path
):
    calls: list[str] = []

    async def fail_status(*_args, **_kwargs):
        calls.append("lifecycle_failed")
        raise RuntimeError("database unavailable")

    session = _teardown_session(
        monkeypatch,
        tmp_path,
        calls,
        lifecycle=SimpleNamespace(
            finish=fail_status, record_end=_raise
        ),
        close_reason="user_initiated",
    )

    asyncio.run(_finish(session))

    assert calls.index("events") < calls.index("delete_room")
    assert calls.index("delete_room") < calls.index("lifecycle_failed")
    assert calls.count("delete_room") == 1


def test_a_slow_status_write_does_not_delay_the_fast_close(monkeypatch, tmp_path):
    calls: list[str] = []
    release = asyncio.Event()

    async def slow_status(*_args, **_kwargs):
        calls.append("status_started")
        await release.wait()
        calls.append("status_done")

    async def record_end(*_args, **_kwargs):
        calls.append("record_end")

    async def run() -> None:
        session = _teardown_session(
            monkeypatch,
            tmp_path,
            calls,
            lifecycle=SimpleNamespace(finish=slow_status, record_end=record_end),
            close_reason="user_initiated",
        )
        finishing = asyncio.create_task(_finish(session))
        await asyncio.sleep(0.01)

        assert calls.index("events") < calls.index("delete_room") < calls.index(
            "status_started"
        )
        assert "status_done" not in calls

        release.set()
        await finishing

    asyncio.run(run())

    assert calls.count("delete_room") == 1
    assert calls.index("status_done") < calls.index("record_end")


def test_a_failed_room_deletion_is_retried_at_the_end_of_finish(
    monkeypatch, tmp_path
):
    calls: list[str] = []
    attempts = 0

    async def flaky_delete() -> None:
        nonlocal attempts
        attempts += 1
        calls.append("delete_room")
        if attempts == 1:
            raise RuntimeError("room unavailable")

    session = _teardown_session(
        monkeypatch, tmp_path, calls, close_reason="user_initiated"
    )
    session.ctx = SimpleNamespace(delete_room=flaky_delete)

    asyncio.run(_finish(session))

    assert attempts == 2
    assert session.room_deleted is True
    assert calls.count("events") == 1
    assert calls.index("events") < calls.index("delete_room")


def test_a_timed_out_room_deletion_is_retried_later(monkeypatch, tmp_path):
    calls: list[str] = []
    attempts = 0
    monkeypatch.setattr(session_runtime, "DELETE_ROOM_TIMEOUT_SECONDS", 0.01)

    async def slow_then_ok() -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            await asyncio.Event().wait()

    session = _teardown_session(
        monkeypatch, tmp_path, calls, close_reason="user_initiated"
    )
    session.ctx = SimpleNamespace(delete_room=slow_then_ok)

    asyncio.run(_finish(session))

    assert attempts == 2
    assert session.room_deleted is True


def test_a_hold_during_pending_consent_does_not_mute_the_reask(monkeypatch):
    monkeypatch.setattr(session_runtime.settings, "VOICE_CONSENT_TIMEOUT_SECONDS", 0)
    monkeypatch.setattr(session_runtime, "CONSENT_REASK_GRACE_SECONDS", 0)
    session = _pipeline_session()
    session.consent = _FakeConsent()
    session.consent_gate = _consent_gate_for(session, session.consent)
    said: list[str] = []
    session.agent_session = SimpleNamespace(
        options=SimpleNamespace(
            preemptive_generation={"enabled": False, "preemptive_tts": False}
        ),
        say=lambda text, **_kwargs: said.append(text),
    )

    session.events.tool_call(
        {
            "tool_call_id": "hold-1",
            "name": "hold_call",
            "args": {},
            "status": "success",
        }
    )
    assert session.call_controller.held is False
    assert session.consent_gate.awaiting is True

    asyncio.run(session._consent_timeout())

    assert any("Please say yes or no." in text for text in said)
    assert session.consent_gate.awaiting is False


def test_fast_close_drains_pending_turn_timing(monkeypatch, tmp_path):
    calls: list[str] = []

    async def persist_turn(_turn_id, _timing) -> None:
        await asyncio.sleep(0.01)
        calls.append("turn_timing")

    async def run() -> None:
        events = VoiceSessionEvents(
            "conversation", publish=lambda _payload: None, persist_turn=persist_turn
        )
        turn = events.begin_turn()
        events.assistant_delta(turn, "hello")
        events.tts_first_audio(turn)
        events.finish_turn(turn)
        session = _teardown_session(
            monkeypatch,
            tmp_path,
            calls,
            events=events,
            close_reason="user_initiated",
        )
        await _finish(session)
        assert "turn_timing" in calls

    asyncio.run(run())


def test_a_failed_consent_resolution_does_not_abort_teardown(monkeypatch, tmp_path):
    calls: list[str] = []

    async def fail_consent() -> set[str]:
        await asyncio.sleep(0)
        calls.append("consent_failed")
        raise RuntimeError("consent side effects failed")

    async def run() -> None:
        session = _teardown_session(
            monkeypatch,
            tmp_path,
            calls,
            consent_resolution_task=asyncio.create_task(fail_consent()),
        )
        await _finish(session)

    asyncio.run(run())

    assert "consent_failed" in calls
    assert "agent_session" in calls
    assert calls.index("stop") < calls.index("upload") < calls.index("finalize")
    assert "delete_room" in calls


def test_a_hung_bridge_close_does_not_block_the_recording_work(monkeypatch, tmp_path):
    calls: list[str] = []
    monkeypatch.setattr(session_runtime, "AGENT_SESSION_CLOSE_TIMEOUT_SECONDS", 0.05)

    async def hang(*_args, **_kwargs):
        await asyncio.sleep(30)

    session = _teardown_session(
        monkeypatch,
        tmp_path,
        calls,
        pipeline_bridge=SimpleNamespace(aclose=hang),
    )

    asyncio.run(_finish(session))

    assert calls.index("stop") < calls.index("upload") < calls.index("finalize")


def test_teardown_waits_for_background_stt_usage_posts(monkeypatch, tmp_path):
    from app.features.litellm.core import background_usage

    calls: list[str] = []
    session = _teardown_session(monkeypatch, tmp_path, calls)

    async def run():
        async def post():
            await asyncio.sleep(0.05)
            calls.append("stt_post")

        task = asyncio.create_task(post())
        background_usage._USAGE_POSTS.add(task)
        task.add_done_callback(background_usage._USAGE_POSTS.discard)
        await _finish(session)

    asyncio.run(run())

    assert calls.index("stt_post") < calls.index("stop")


def test_the_provider_session_closes_and_bills_before_the_recording_work(
    monkeypatch, tmp_path
):
    calls: list[str] = []

    def record(name: str):
        async def call(*_args, **_kwargs):
            calls.append(name)
            return True

        return call

    path = tmp_path / "call.ogg"
    path.write_bytes(b"ogg")
    monkeypatch.setattr(session_runtime, "upload_raw_recording", record("upload"))
    monkeypatch.setattr(session_runtime, "finalize_recording", record("finalize"))
    monkeypatch.setattr(
        session_runtime, "write_recording_status", lambda *_a, **_k: None
    )
    session = SimpleNamespace(
        ctx=SimpleNamespace(delete_room=record("delete_room")),
        room_deleted=False,
        claims=_claims(),
        agent_settings={},
        recording=SimpleNamespace(path=path, started_at=None, stop=record("stop")),
        recording_uncertain=False,
        recording_withdrawn=False,
        recording_status_task=None,
        introduction_task=None,
        consent_turn=None,
        consent_timeout=None,
        consent=None,
        consent_resolution_task=None,
        redaction_policy=RedactionPolicy(),
        lifecycle=SimpleNamespace(
            finish=record("lifecycle"), record_end=record("record_end")
        ),
        realtime_tokens=RealtimeCallTokens(),
        events=SimpleNamespace(close=lambda *_a, **_k: None, aclose=record("events")),
        agent_session=SimpleNamespace(aclose=record("agent_session")),
        pipeline_bridge=SimpleNamespace(aclose=record("bridge")),
        knowledge_prefetcher=None,
        realtime_transcript=None,
        realtime_usage=None,
        stt_usage=SimpleNamespace(flush=record("stt_usage")),
        failed=False,
        close_reason="participant_disconnected",
        close_failed=False,
        close_code=None,
    )

    asyncio.run(_finish(session))

    assert calls.index("agent_session") < calls.index("stop")
    assert calls.index("stt_usage") < calls.index("stop")
    assert calls.index("stop") < calls.index("upload") < calls.index("finalize")


def test_teardown_signals_the_transcript_webhook_after_redaction_flush(
    monkeypatch, tmp_path
):
    calls: list[str] = []
    session = _teardown_session(monkeypatch, tmp_path, calls)

    class _Batcher:
        async def aclose(self, flush=True):
            calls.append("redaction_flush")

        async def mark_failed(self):
            calls.append("redaction_failed")

    async def record_close(*_args, **_kwargs):
        calls.append("events_aclose")

    async def notify(_claims):
        calls.append("webhook")

    session.redaction_batcher = _Batcher()
    session.events = SimpleNamespace(
        close=lambda *_args, **_kwargs: calls.append("events_close"),
        aclose=record_close,
    )
    monkeypatch.setattr(session_runtime, "notify_transcript_webhook_ready", notify)

    asyncio.run(_finish(session))

    assert calls.count("webhook") == 1
    assert calls.index("redaction_flush") < calls.index("webhook")
    assert calls.index("webhook") < calls.index("events_close")


def test_teardown_still_signals_the_webhook_when_redaction_flush_fails(
    monkeypatch, tmp_path
):
    calls: list[str] = []
    session = _teardown_session(monkeypatch, tmp_path, calls)

    class _Batcher:
        async def aclose(self, flush=True):
            calls.append("redaction_flush" if flush else "redaction_close")
            if flush:
                raise RuntimeError("flush failed")

        async def mark_failed(self):
            calls.append("redaction_failed")

    async def notify(_claims):
        calls.append("webhook")

    session.redaction_batcher = _Batcher()
    monkeypatch.setattr(session_runtime, "notify_transcript_webhook_ready", notify)

    asyncio.run(_finish(session))

    assert calls.index("redaction_failed") < calls.index("webhook")
    assert "delete_room" in calls


def test_teardown_ignores_a_failing_transcript_webhook_signal(monkeypatch, tmp_path):
    calls: list[str] = []
    session = _teardown_session(monkeypatch, tmp_path, calls)

    async def notify(_claims):
        calls.append("webhook")
        raise RuntimeError("signal failed")

    monkeypatch.setattr(session_runtime, "notify_transcript_webhook_ready", notify)

    asyncio.run(_finish(session))

    assert calls.count("webhook") == 1
    assert "delete_room" in calls


def test_cancelled_transcript_webhook_signal_is_not_replayed(monkeypatch, tmp_path):
    calls: list[str] = []
    session = _teardown_session(monkeypatch, tmp_path, calls)

    async def notify(_claims):
        calls.append("webhook")
        await asyncio.Event().wait()

    monkeypatch.setattr(session_runtime, "notify_transcript_webhook_ready", notify)

    async def run() -> None:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(_finish(session), timeout=0.2)
        assert session.transcript_webhook_notified is True
        await session_runtime._notify_transcript_webhook_ready(session)

    asyncio.run(run())

    assert calls.count("webhook") == 1


def test_the_opening_is_spoken_only_after_the_recorder_starts():
    spoken: list[str] = []

    async def scenario():
        session = _pipeline_session()
        session.agent_session.say = lambda text, **_kwargs: spoken.append(text)
        session.consent = SimpleNamespace(audio_granted=True)
        recorder_started = asyncio.Event()

        async def start_recorder():
            await recorder_started.wait()
            return {"audio"}

        session.consent_resolution_task = asyncio.create_task(start_recorder())

        assert session.speak_after_recording_starts("I am Ava.") is True
        await asyncio.sleep(0)
        assert spoken == []

        recorder_started.set()
        await session.opening_speech_task
        return session

    session = asyncio.run(scenario())

    assert spoken == ["I am Ava."]
    assert session.pending_assistant_text == "I am Ava."


def test_the_opening_stays_in_the_turn_without_a_recording():
    session = _pipeline_session()
    session.consent = SimpleNamespace(audio_granted=False)
    session.consent_resolution_task = SimpleNamespace()

    assert session.speak_after_recording_starts("I am Ava.") is False


def test_session_events_publish_the_primary_agent_state():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)
    identity = {
        "id": "flow-1",
        "name": "Support Agent",
        "versionId": "version-1",
        "role": "primary",
        "depth": 0,
    }

    events.set_agent(identity)
    events.agent_state("session_start")

    assert published[-1]["type"] == "agent.state"
    assert published[-1]["agent"] == identity
    assert published[-1]["reason"] == "session_start"


def test_session_events_stamp_the_answering_agent_on_the_transcript():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)
    events.set_agent(
        {
            "id": "flow-1",
            "name": "Support Agent",
            "versionId": "version-1",
            "role": "primary",
            "depth": 0,
        }
    )

    turn_id = events.begin_turn()
    events.assistant_delta(turn_id, "Hello there")
    events.finish_turn(turn_id, persist=False)

    transcript = [event for event in published if event["type"] == "transcript.final"]
    assert transcript[-1]["agent"]["name"] == "Support Agent"
    assert transcript[-1]["agent"]["depth"] == 0


def test_the_opening_is_spoken_only_after_the_recorder_starts():
    spoken: list[str] = []

    async def scenario():
        session = _pipeline_session()
        session.agent_session.say = lambda text, **_kwargs: spoken.append(text)
        session.consent = SimpleNamespace(audio_granted=True)
        recorder_started = asyncio.Event()

        async def start_recorder():
            await recorder_started.wait()
            return {"audio"}

        session.consent_resolution_task = asyncio.create_task(start_recorder())

        assert session.speak_after_recording_starts("I am Ava.") is True
        await asyncio.sleep(0)
        assert spoken == []

        recorder_started.set()
        await session.opening_speech_task
        return session

    session = asyncio.run(scenario())

    assert spoken == ["I am Ava."]
    assert session.pending_assistant_text == "I am Ava."


def test_the_opening_stays_in_the_turn_without_a_recording():
    session = _pipeline_session()
    session.consent = SimpleNamespace(audio_granted=False)
    session.consent_resolution_task = SimpleNamespace()

    assert session.speak_after_recording_starts("I am Ava.") is False
