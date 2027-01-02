"""Turn-lifecycle tests for #373 (S9).

The LiveKit session and room are faked, and the chat engine bridge is scripted,
so these tests cover the orchestration without a provider, database, or room.
They verify both first-speaker modes, the resolved introduction, the spoken-style
guidance, two turns over one chat context, barge-in cancellation, provider
errors, one engine call/tool report per turn, and a clean caller disconnect.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_orchestration.py -q
"""

from __future__ import annotations

import asyncio
import time
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from livekit.agents import AutoSubscribe, llm, stt
from livekit.plugins import elevenlabs

from voice_agent.call_analysis import CallAnalysis
from voice_agent import call_control, session_runtime, stt_adapter
from app.features.litellm.tts.litellm_tts_provider import LiteLLMTTSProvider
from voice_agent.chat_bridge import VoiceChatBridge, VoiceTurnFrame, build_voice_llm_request
from voice_agent.consent.gate import RECORDING_REQUEST
from voice_agent.contracts import (
    ERROR_CODE_CREDENTIALS_UNAVAILABLE,
    ERROR_CODE_INVALID_CONFIG,
    ERROR_CODE_UPSTREAM,
    WS_CLOSE_BAD_CONFIG,
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_NORMAL,
    WS_CLOSE_UPSTREAM_FAILURE,
)
from voice_agent.events import (
    VOICE_EVENT_TOPIC,
    RoomEventPublisher,
    VoiceSessionEvents,
    close_code_for,
    configuration_error_code,
    error_code_for_source,
)
from voice_agent.llm_adapter import VoiceEngineLLM
from voice_agent.metadata import VoiceJobClaims
from voice_agent.session_runtime import (
    introduction_for,
    introduction_instruction,
    run_session,
)
from voice_agent.tts_adapter import LiteLLMTTS

from .voice_test_helpers import FakeConversationLifecycle

FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")

SPOKEN_STYLE_GUIDANCE = (
    "Use short, plain spoken sentences. No Markdown or formatting. Write emails, "
    "phone numbers, URLs, and codes exactly as written."
)


def _claims() -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id=str(uuid4()),
        mode="live",
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
        username="voice-tester",
        email="voice-tester@example.com",
    )


def _settings(**overrides) -> dict:
    settings = {
        "agentName": "Support Agent",
        "engineMode": "pipeline",
        "firstSpeaker": "ai",
        "introduction": "Hi Alice from Acme.",
        "callRecordingConsentRequired": False,
        "llm": {"provider": "openai", "model": "gpt-4o-mini"},
        "stt": {"provider": "elevenlabs", "model": "scribe_v1"},
        "tts": {"provider": "openai", "model": "tts-1"},
        "ttsVoice": {"language": "en-US", "voice": "alloy"},
        "persona": {"systemPrompt": "Goal:\nHelp the caller."},
        "spokenStyleGuidance": SPOKEN_STYLE_GUIDANCE,
        "tools": [],
        "knowledgeBase": {"names": []},
        "skills": [],
        "memory": {},
    }
    settings.update(overrides)
    return settings


class _FakeTurnTimingRecorder:
    instances: list["_FakeTurnTimingRecorder"] = []

    def __init__(self, claims: VoiceJobClaims) -> None:
        self.claims = claims
        self.turns: list[tuple[int, dict]] = []
        self.instances.append(self)

    async def __call__(self, turn_id: int, timing: dict) -> None:
        self.turns.append((turn_id, timing))


@pytest.fixture(autouse=True)
def voice_persistence(monkeypatch):
    _FakeTurnTimingRecorder.instances = []
    FakeConversationLifecycle.instances = []
    introductions: list[str] = []

    async def fake_persist_introduction(_claims, _agent_settings, text) -> None:
        introductions.append(text)

    monkeypatch.setattr(
        session_runtime, "persist_voice_introduction", fake_persist_introduction
    )
    monkeypatch.setattr(
        session_runtime, "VoiceTurnTimingRecorder", _FakeTurnTimingRecorder
    )
    monkeypatch.setattr(
        session_runtime, "VoiceConversationLifecycle", FakeConversationLifecycle
    )
    warm_ups: list[str] = []

    async def fake_tts_warm(self, _request, _user) -> None:
        warm_ups.append("tts")

    monkeypatch.setattr(LiteLLMTTSProvider, "warm", fake_tts_warm)
    monkeypatch.setattr(
        VoiceChatBridge, "start_warm_up", lambda self: warm_ups.append("chat graph")
    )
    return SimpleNamespace(
        warm_ups=warm_ups,
        recorders=_FakeTurnTimingRecorder.instances,
        lifecycles=FakeConversationLifecycle.instances,
        introductions=introductions,
    )


# ---------------------------------------------------------------------------
# Fake room and job context
# ---------------------------------------------------------------------------


class _FakeLocalParticipant:
    def __init__(self) -> None:
        self.published: list[dict] = []

    async def publish_data(
        self,
        data: bytes,
        *,
        reliable: bool = True,
        topic: str | None = None,
        **_kwargs,
    ) -> None:
        self.published.append(
            {
                "payload": json.loads(data.decode("utf-8")),
                "reliable": reliable,
                "topic": topic,
            }
        )


class _FailingLocalParticipant:
    async def publish_data(self, *_args, **_kwargs) -> None:
        raise RuntimeError("room is gone")


class _FakeRoom:
    def __init__(self, local_participant=None) -> None:
        self.name = "voice-room"
        self.handlers: dict[str, object] = {}
        self.local_participant = local_participant or _FakeLocalParticipant()

    def on(self, event: str, callback) -> None:
        self.handlers[event] = callback


class _FakeVAD:
    def __init__(self) -> None:
        self.options: dict = {}

    def update_options(self, **options) -> None:
        self.options.update(options)


class _FakeJobContext:
    def __init__(self) -> None:
        self.room = _FakeRoom()
        self.proc = SimpleNamespace(userdata={"vad": _FakeVAD()})
        self.caller = SimpleNamespace(identity=f"user-{USER_ID}")
        self.session_directory = Path(tempfile.gettempdir())
        self.connected: list[dict] = []
        self.participant_requests: list[str] = []
        self.shutdowns: list[str] = []
        self.shutdown_callbacks: list = []
        self.deleted_rooms = 0

    async def connect(self, **kwargs) -> None:
        self.connected.append(kwargs)

    async def wait_for_participant(self, *, identity: str):
        self.participant_requests.append(identity)
        return self.caller

    def add_shutdown_callback(self, callback) -> None:
        assert callback.__code__, "LiveKit registers only functions and methods"
        self.shutdown_callbacks.append(callback)

    def shutdown(self, reason: str) -> None:
        self.shutdowns.append(reason)

    async def delete_room(self) -> None:
        self.deleted_rooms += 1


def _capture_voice_session(monkeypatch):
    holder: dict[str, object] = {}
    original = session_runtime.VoiceSession

    def capture(*args, **kwargs):
        session = original(*args, **kwargs)
        holder["session"] = session
        return session

    monkeypatch.setattr(session_runtime, "VoiceSession", capture)
    return holder


def _control_tool_call(
    session, name: str, args: dict | None = None, call_id: str = "control-1"
) -> None:
    session.events.tool_call(
        {
            "tool_call_id": call_id,
            "name": name,
            "args": args or {},
            "status": "success",
        }
    )


def _fake_agent_session(monkeypatch, *, on_start=None, start_error=None):
    class FakeAgentSession:
        instances: list = []

        def __init__(self, **options) -> None:
            self.options = options
            self.handlers: dict[str, object] = {}
            self.calls: list[str] = []
            self.said: list[tuple[str, bool]] = []
            self.started: dict | None = None
            self.closed = False
            self.current_agent = "primary-agent"
            self.updated_agents: list[object] = []
            self.audio_toggles: list[bool] = []
            self.interrupted: list[bool] = []
            self.output = SimpleNamespace(set_audio_enabled=self.audio_toggles.append)
            FakeAgentSession.instances.append(self)

        def on(self, event: str, callback) -> None:
            self.handlers[event] = callback

        def update_agent(self, agent) -> None:
            self.current_agent = agent
            self.updated_agents.append(agent)
            self.calls.append("update_agent")

        def interrupt(self, *, force: bool = False) -> None:
            self.interrupted.append(force)

        def say(self, text: str, *, add_to_chat_ctx: bool = True):
            self.said.append((text, add_to_chat_ctx))
            self.calls.append("say")
            return _FakeSpeechHandle(self.calls, text)

        async def start(self, **kwargs) -> None:
            self.calls.append("start")
            if start_error is not None:
                raise start_error
            self.started = kwargs
            if on_start is not None:
                result = on_start(self)
                if asyncio.iscoroutine(result):
                    await result

        async def aclose(self) -> None:
            self.calls.append("aclose")
            self.closed = True

    monkeypatch.setattr(session_runtime, "AgentSession", FakeAgentSession)
    return FakeAgentSession


class _FakeSpeechHandle:
    def __init__(self, calls: list[str], text: str) -> None:
        self._calls = calls
        self._text = text

    async def wait_for_playout(self) -> None:
        await asyncio.sleep(0)
        self._calls.append(f"played:{self._text}")


def _payloads(ctx: _FakeJobContext) -> list[dict]:
    return [entry["payload"] for entry in ctx.room.local_participant.published]


def _of_type(events: list[dict], event_type: str) -> list[dict]:
    return [event for event in events if event["type"] == event_type]


def _disconnect_on_start(ctx: _FakeJobContext):
    def on_start(_session) -> None:
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    return on_start


# ---------------------------------------------------------------------------
# Stable session events
# ---------------------------------------------------------------------------


def test_session_events_cover_state_transcripts_tools_errors_and_timing():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.state("initializing")
    events.state("idle", "initializing")
    events.state("idle")
    events.caller_transcript("   ")
    events.caller_transcript("  hello there  ")
    events.stt_final(120)
    turn = events.begin_turn()
    events.assistant_delta(turn, "Hi ")
    events.assistant_delta(turn, "there.")
    events.tts_first_audio()
    events.tool_call({"name": "demo_lookup"}, turn_id=turn)
    events.error("upstream_error", "provider down", retryable=True, turn_id=turn)
    events.finish_turn(turn)
    events.close("participant_disconnected")
    events.close("error", error=True)

    assert [event["type"] for event in published] == [
        "session.state",
        "session.state",
        "transcript.final",
        "tool.call",
        "error",
        "transcript.final",
        "timing",
        "timing",
        "session.closed",
    ]
    states = _of_type(published, "session.state")
    assert [(state["state"], state["previousState"]) for state in states] == [
        ("connecting", None),
        ("idle", "connecting"),
    ]
    assert _of_type(published, "transcript.final")[0]["text"] == "hello there"
    assert _of_type(published, "transcript.final")[0]["role"] == "user"
    assistant = _of_type(published, "transcript.final")[1]
    assert assistant["role"] == "assistant"
    assert assistant["text"] == "Hi there."
    assert assistant["turnId"] == turn
    assert _of_type(published, "tool.call")[0]["tool"] == {"name": "demo_lookup"}
    error = _of_type(published, "error")[0]
    assert error["code"] == "upstream_error"
    assert error["retryable"] is True
    turn_timing = [event for event in _of_type(published, "timing") if event["stage"] == "turn"][0]
    assert turn_timing["interrupted"] is False
    assert turn_timing["firstDeltaMs"] is not None
    voice_timing = turn_timing["voice_turn_timing"]
    assert set(voice_timing) == {
        "engine",
        "reference",
        "stt_ms",
        "llm_first_token_ms",
        "tts_first_audio_ms",
        "turn_total_ms",
        "endpointing_ms",
        "caller_to_speaking_ms",
        "turn_kind",
        "turn_index",
        "t1_vad_end_ms",
        "t2_eot_ms",
        "t3_stt_final_ms",
        "t4_llm_start_ms",
        "t5_first_token_ms",
        "t6_tts_start_ms",
        "t7_first_tts_frame_ms",
        "t8_first_publish_ms",
    }
    assert voice_timing["turn_kind"] == "caller"
    assert voice_timing["turn_index"] == 1
    assert voice_timing["engine"] == "pipeline"
    assert voice_timing["reference"] is None
    assert voice_timing["stt_ms"] == 120
    assert voice_timing["llm_first_token_ms"] is not None
    assert voice_timing["tts_first_audio_ms"] is not None
    assert voice_timing["turn_total_ms"] is not None
    assert voice_timing["endpointing_ms"] is None
    assert voice_timing["caller_to_speaking_ms"] is None
    assert voice_timing["t1_vad_end_ms"] is None
    assert voice_timing["t4_llm_start_ms"] is None
    assert turn_timing["durationMs"] == voice_timing["turn_total_ms"]
    assert len(_of_type(published, "session.closed")) == 1
    assert _of_type(published, "session.closed")[0]["code"] == WS_CLOSE_NORMAL


def test_late_tts_marks_never_land_on_the_next_turn():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    first = events.begin_turn()
    second = events.begin_turn()
    assert events.current_turn_id() == second

    events.tts_synthesis_started(first)
    events.tts_first_frame(first)
    events.tts_first_audio(first)
    events.finish_turn(second, persist=False)

    timings = [
        event["voice_turn_timing"]
        for event in _of_type(published, "timing")
        if event["stage"] == "turn"
    ]
    latest = timings[-1]
    assert latest["t6_tts_start_ms"] is None
    assert latest["t7_first_tts_frame_ms"] is None
    assert latest["t8_first_publish_ms"] is None


def test_microphone_activity_shows_processing_before_livekit_commits_the_turn():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.state("listening", "idle")
    events.user_state("speaking")
    events.user_state("listening")
    events.state("thinking", "listening")
    events.state("speaking", "thinking")
    events.state("listening", "speaking")

    states = [
        (event["state"], event["previousState"])
        for event in _of_type(published, "session.state")
    ]
    assert states == [
        ("listening", "idle"),
        ("processing", "listening"),
        ("speaking", "processing"),
        ("listening", "speaking"),
    ]


def test_microphone_input_from_idle_reports_idle_as_the_previous_state():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.state("idle", "initializing")
    events.user_state("listening")

    state = _of_type(published, "session.state")[-1]
    assert (state["state"], state["previousState"]) == ("processing", "idle")


def test_speaking_again_during_processing_returns_to_listening():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.state("listening", "idle")
    events.user_state("listening")
    events.user_state("speaking")

    states = [event["state"] for event in _of_type(published, "session.state")]
    assert states == ["listening", "processing", "listening"]


def test_user_stopping_while_the_agent_speaks_keeps_speaking():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.state("speaking", "processing")
    events.user_state("listening")

    [state] = _of_type(published, "session.state")
    assert state["state"] == "speaking"


def test_empty_transcript_returns_to_listening():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.state("listening", "idle")
    events.user_state("listening")
    events.empty_transcript()

    states = [event["state"] for event in _of_type(published, "session.state")]
    assert states == ["listening", "processing", "listening"]


def test_pipeline_final_transcript_keeps_the_caller_stop_for_endpointing():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    session = session_runtime.VoiceSession(
        ctx=None,
        claims=_claims(),
        agent_settings={},
        started_at=0.0,
        events=events,
        lifecycle=None,
        caller_identity="caller",
    )

    events.state("listening", "idle")
    events.user_state("speaking")
    events.user_state("listening")
    session.on_user_input_transcribed(
        SimpleNamespace(is_final=True, transcript="hello there")
    )
    turn = events.begin_turn()
    events.assistant_delta(turn, "Hi.")
    events.tts_first_audio()
    events.finish_turn(turn)

    [timing_event] = [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]
    voice_timing = timing_event["voice_turn_timing"]
    assert voice_timing["endpointing_ms"] is not None
    assert voice_timing["caller_to_speaking_ms"] is not None


def test_an_interim_transcript_warms_the_knowledge_base_prefetch():
    prefetched: list[str] = []
    session = session_runtime.VoiceSession(
        ctx=None,
        claims=_claims(),
        agent_settings={},
        started_at=0.0,
        events=VoiceSessionEvents("conversation-1", publish=lambda _event: None),
        lifecycle=None,
        caller_identity="caller",
        knowledge_prefetcher=SimpleNamespace(
            prefetch=prefetched.append,
            start_turn=lambda: None,
        ),
    )

    session.on_user_input_transcribed(
        SimpleNamespace(is_final=False, transcript="what is the refund")
    )
    session.on_user_input_transcribed(
        SimpleNamespace(is_final=True, transcript="what is the refund policy?")
    )

    assert prefetched == ["what is the refund"]


def test_caller_stop_to_final_and_first_audio_are_measured_on_a_streaming_stt_turn():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.state("listening", "idle")
    events.user_state("speaking")
    events.user_state("listening")
    events.caller_transcript("hello there")
    turn = events.begin_turn()
    events.assistant_delta(turn, "Hi.")
    events.tts_first_audio()
    events.finish_turn(turn)

    [timing_event] = [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]
    voice_timing = timing_event["voice_turn_timing"]
    assert voice_timing["stt_ms"] is None
    assert voice_timing["endpointing_ms"] is not None
    assert voice_timing["caller_to_speaking_ms"] is not None
    assert voice_timing["turn_total_ms"] is not None
    assert voice_timing["t1_vad_end_ms"] == 0
    assert voice_timing["t2_eot_ms"] is not None
    assert voice_timing["t4_llm_start_ms"] is not None
    assert voice_timing["t5_first_token_ms"] is not None
    assert voice_timing["t8_first_publish_ms"] is not None
    assert voice_timing["turn_kind"] == "caller"
    assert voice_timing["turn_index"] == 1


def test_a_speculative_turn_still_records_the_caller_final_once_it_arrives():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.state("listening", "idle")
    events.user_state("speaking")
    events.user_state("listening")
    turn = events.begin_turn()
    events.assistant_delta(turn, "Hi.")
    events.caller_transcript("hello there")
    events.tts_first_audio()
    events.finish_turn(turn)

    [timing_event] = [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]
    voice_timing = timing_event["voice_turn_timing"]
    assert voice_timing["endpointing_ms"] is not None
    assert voice_timing["caller_to_speaking_ms"] is not None


def test_finished_turn_persists_the_same_timing_object_as_its_event():
    published: list[dict] = []
    persisted: list[tuple[int, dict]] = []

    async def persist(turn_id: int, timing: dict) -> None:
        persisted.append((turn_id, timing))

    events = VoiceSessionEvents(
        "conversation-1",
        publish=published.append,
        persist_turn=persist,
    )

    async def run() -> int:
        events.stt_final(80)
        turn = events.begin_turn()
        events.assistant_delta(turn, "Hello.")
        events.tts_first_audio()
        events.finish_turn(turn)
        events.finish_turn(turn)
        await events.aclose()
        return turn

    turn = asyncio.run(run())

    [timing_event] = [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]
    assert persisted == [(turn, timing_event["voice_turn_timing"])]
    assert persisted[0][1]["stt_ms"] == 80
    assert len([event for event in _of_type(published, "timing") if event["stage"] == "turn"]) == 1


def test_first_audio_after_the_text_finished_still_lands_on_that_turn():
    published: list[dict] = []
    persisted: list[tuple[int, dict]] = []

    async def persist(turn_id: int, timing: dict) -> None:
        persisted.append((turn_id, timing))

    events = VoiceSessionEvents(
        "conversation-1",
        publish=published.append,
        persist_turn=persist,
    )

    async def run() -> int:
        events.state("listening", "idle")
        events.user_state("speaking")
        events.user_state("listening")
        events.caller_transcript("hello there")
        turn = events.begin_turn()
        events.assistant_delta(turn, "Hi.")
        events.finish_turn(turn)
        await asyncio.sleep(0)
        assert persisted == []
        events.tts_first_audio()
        await events.aclose()
        return turn

    turn = asyncio.run(run())

    [row] = persisted
    turn_id, timing = row
    assert turn_id == turn
    assert timing["tts_first_audio_ms"] is not None
    assert timing["caller_to_speaking_ms"] is not None


def test_unpersisted_turn_emits_timing_without_touching_the_previous_row():
    published: list[dict] = []
    persisted: list[tuple[int, dict]] = []

    async def persist(turn_id: int, timing: dict) -> None:
        persisted.append((turn_id, timing))

    events = VoiceSessionEvents(
        "conversation-1",
        publish=published.append,
        persist_turn=persist,
    )

    class _UnpersistedBridge:
        async def stream_turn(self, transcript: str, **kwargs):
            yield VoiceTurnFrame(kind="delta", text="Sorry, I could not finish.")
            yield VoiceTurnFrame(kind="done", payload=False)

    adapter = VoiceEngineLLM(
        bridge=_UnpersistedBridge(),
        model="m",
        provider="p",
        events=events,
    )

    async def run() -> None:
        events.stt_final(10)
        [chunk async for chunk in adapter.chat(chat_ctx=_chat_context(("user", "hi")))]
        await events.aclose()

    asyncio.run(run())

    [timing_event] = [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]
    assert timing_event["interrupted"] is False
    assert persisted == []


def test_interrupted_turn_emits_timing_but_never_persists_partial_audio():
    published: list[dict] = []
    persisted: list[tuple[int, dict]] = []

    async def persist(turn_id: int, timing: dict) -> None:
        persisted.append((turn_id, timing))

    events = VoiceSessionEvents(
        "conversation-1",
        publish=published.append,
        persist_turn=persist,
    )

    events.stt_final(50)
    turn = events.begin_turn()
    events.assistant_delta(turn, "Half an ans")
    events.state("speaking")
    events.cancel_turn(turn)
    asyncio.run(events.aclose())

    [timing_event] = [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]
    assert timing_event["interrupted"] is True
    assert persisted == []


def test_cancelled_turn_discards_partial_assistant_text_and_clears_state():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    first = events.begin_turn()
    events.assistant_delta(first, "Half an ans")
    events.state("speaking")
    second = events.begin_turn()
    events.finish_turn(first)

    assert second == first + 1
    assert _of_type(published, "transcript.final") == []
    timings = [event for event in _of_type(published, "timing") if event["stage"] == "turn"]
    assert [timing["interrupted"] for timing in timings] == [True]
    assert timings[0]["turnId"] == first


def test_event_and_close_codes_preserve_the_realtime_taxonomy():
    assert close_code_for("participant_disconnected") == WS_CLOSE_NORMAL
    assert close_code_for("job_shutdown") == WS_CLOSE_NORMAL
    assert close_code_for("error") == WS_CLOSE_UPSTREAM_FAILURE
    assert close_code_for("something_unknown") == WS_CLOSE_NORMAL
    assert close_code_for("something_unknown", error=True) == WS_CLOSE_UPSTREAM_FAILURE
    assert (
        close_code_for("error", error=True, code=ERROR_CODE_INVALID_CONFIG)
        == WS_CLOSE_BAD_CONFIG
    )
    assert (
        close_code_for("error", error=True, code=ERROR_CODE_CREDENTIALS_UNAVAILABLE)
        == WS_CLOSE_FORBIDDEN
    )

    def code(**kwargs):
        return configuration_error_code(
            provider=kwargs.get("provider", "openai"),
            model=kwargs.get("model", "gpt-4o-mini"),
        )

    assert code(provider=None) == ERROR_CODE_INVALID_CONFIG
    assert code(model=None) == ERROR_CODE_INVALID_CONFIG
    assert code() is None
    assert error_code_for_source(object()) == ERROR_CODE_UPSTREAM


def test_room_event_publisher_uses_the_voice_topic_and_survives_a_dead_room():
    room = _FakeRoom()

    async def publish() -> None:
        publisher = RoomEventPublisher(room)
        publisher({"type": "session.state", "state": "listening"})
        await publisher.aclose()

    asyncio.run(publish())

    [entry] = room.local_participant.published
    assert entry["payload"] == {"type": "session.state", "state": "listening"}
    assert entry["reliable"] is True
    assert entry["topic"] == VOICE_EVENT_TOPIC

    dead_room = _FakeRoom(_FailingLocalParticipant())

    async def publish_to_dead_room() -> None:
        publisher = RoomEventPublisher(dead_room)
        publisher({"type": "error", "code": "upstream_error"})
        await publisher.aclose()

    asyncio.run(publish_to_dead_room())


def test_room_event_publisher_keeps_fifo_order_and_flushes_on_close():
    async def scenario() -> None:
        class _SlowLocalParticipant:
            def __init__(self) -> None:
                self.payloads: list[dict] = []
                self.started = asyncio.Event()
                self.release = asyncio.Event()

            async def publish_data(
                self,
                data: bytes,
                *,
                reliable: bool = True,
                topic: str | None = None,
                **_kwargs,
            ) -> None:
                payload = json.loads(data.decode("utf-8"))
                if payload["sequence"] == 0:
                    self.started.set()
                    await self.release.wait()
                self.payloads.append(payload)

        participant = _SlowLocalParticipant()
        room = _FakeRoom(participant)
        publisher = RoomEventPublisher(room)
        for sequence in range(3):
            publisher({"sequence": sequence})

        await asyncio.wait_for(participant.started.wait(), timeout=1.0)
        assert participant.payloads == []

        participant.release.set()
        await publisher.aclose()

        assert [payload["sequence"] for payload in participant.payloads] == [0, 1, 2]

    asyncio.run(scenario())


def test_room_event_publisher_drops_events_after_close():
    async def scenario() -> None:
        room = _FakeRoom()
        publisher = RoomEventPublisher(room)
        publisher({"type": "first"})
        await publisher.aclose()
        publisher({"type": "second"})
        await asyncio.sleep(0)

        assert [entry["payload"] for entry in room.local_participant.published] == [
            {"type": "first"}
        ]

    asyncio.run(scenario())


# ---------------------------------------------------------------------------
# Runtime orchestration
# ---------------------------------------------------------------------------


def test_introduction_is_used_only_for_an_ai_first_speaker():
    assert introduction_for({"firstSpeaker": "AI", "introduction": "  Hi  "}) == "Hi"
    assert introduction_for({"firstSpeaker": "human", "introduction": "Hi"}) is None
    assert introduction_for({"introduction": "Hi"}) is None
    assert introduction_for({"firstSpeaker": "ai", "introduction": "   "}) is None


def test_introduction_is_published_and_persisted_once(monkeypatch, voice_persistence):
    published: list[dict] = []
    session = session_runtime.VoiceSession(
        ctx=None,
        claims=_claims(),
        agent_settings=_settings(),
        started_at=0.0,
        events=VoiceSessionEvents("conversation-1", publish=published.append),
        lifecycle=None,
        caller_identity="caller",
    )

    async def run() -> None:
        session.persist_introduction()
        session.persist_introduction()
        await session.introduction_task

    asyncio.run(run())

    [intro] = _of_type(published, "transcript.final")
    assert intro["role"] == "assistant"
    assert intro["text"] == "Hi Alice from Acme."
    assert intro["turnId"] == 0
    assert voice_persistence.introductions == ["Hi Alice from Acme."]


def test_realtime_introduction_instruction_keeps_the_configured_text_verbatim():
    instruction = introduction_instruction("Hello, this is Tata support.")

    assert instruction.endswith("\n\nHello, this is Tata support.")
    assert "exactly as written" in instruction
    assert "word for word" in instruction
    assert "do not add a greeting" in instruction


def test_ai_first_speaks_the_resolved_introduction_and_wires_the_pipeline(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    claims = _claims()

    asyncio.run(run_session(ctx, claims, _settings()))

    [session] = fake_session.instances
    assert session.calls == ["start", "say", "aclose"]
    assert session.said == [("Hi Alice from Acme.", False)]
    assert session.closed is True
    assert session.started["room"] is ctx.room
    assert session.started["room_options"].participant_identity == ctx.caller.identity
    assert session.started["room_options"].audio_output is True

    options = session.options
    assert options["vad"] is ctx.proc.userdata["vad"]
    assert isinstance(options["stt"], stt.StreamAdapter)
    assert isinstance(options["llm"], VoiceEngineLLM)
    assert options["llm"].model == "gpt-4o-mini"
    assert options["llm"].provider == "openai"
    assert isinstance(options["tts"], LiteLLMTTS)
    provider = options["tts"]._stream_synthesize.__self__
    assert options["tts"]._stream_synthesize == provider.stream_synthesize
    assert options["turn_handling"]["turn_detection"] == "vad"
    assert options["turn_handling"]["endpointing"] == {"min_delay": 0.4, "max_delay": 3.0}
    assert options["turn_handling"]["interruption"] == {
        "enabled": True,
        "mode": "vad",
        "resume_false_interruption": False,
        "false_interruption_timeout": None,
    }
    assert options["turn_handling"]["preemptive_generation"] == {
        "enabled": False,
        "preemptive_tts": False,
    }

    assert ctx.connected == [{"auto_subscribe": AutoSubscribe.AUDIO_ONLY}]
    assert ctx.participant_requests == [f"user-{USER_ID}"]
    assert ctx.shutdowns == []
    assert ctx.deleted_rooms == 1

    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    assert voice_persistence.introductions == ["Hi Alice from Acme."]

    events = _payloads(ctx)
    assert _of_type(events, "error") == []
    [intro] = _of_type(events, "transcript.final")
    assert intro["role"] == "assistant"
    assert intro["text"] == "Hi Alice from Acme."
    assert intro["turnId"] == 0
    [closed] = _of_type(events, "session.closed")
    assert closed["reason"] == "participant_disconnected"
    assert closed["code"] == WS_CLOSE_NORMAL
    assert events[-1] is closed


def test_an_analyzed_call_is_marked_at_the_end_and_analyzed_only_after_teardown(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    saved: list[str] = []

    async def save(_self, analysis) -> None:
        saved.append(analysis["status"])

    async def analyze(_self) -> dict:
        assert ctx.deleted_rooms == 1
        return {}

    monkeypatch.setattr(CallAnalysis, "_save", save)
    monkeypatch.setattr(CallAnalysis, "_analyze", analyze)

    asyncio.run(run_session(ctx, _claims(), _settings(analysis={"enabled": True})))
    assert saved == ["pending"]

    asyncio.run(ctx.shutdown_callbacks[-1]())
    assert saved == ["pending", "completed"]


def test_a_call_cancelled_after_its_transcript_was_saved_is_still_analyzed(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    saved: list[str] = []

    async def save(_self, analysis) -> None:
        saved.append(analysis["status"])

    async def analyze(_self) -> dict:
        return {}

    async def scenario() -> None:
        slow_step = asyncio.Event()

        async def hang() -> None:
            slow_step.set()
            await asyncio.sleep(60)

        monkeypatch.setattr(ctx, "delete_room", hang)
        call = asyncio.create_task(
            run_session(ctx, _claims(), _settings(analysis={"enabled": True}))
        )
        await asyncio.wait_for(slow_step.wait(), timeout=10)
        call.cancel()
        await asyncio.gather(call, return_exceptions=True)
        await ctx.shutdown_callbacks[-1]()

    monkeypatch.setattr(CallAnalysis, "_save", save)
    monkeypatch.setattr(CallAnalysis, "_analyze", analyze)
    asyncio.run(scenario())

    assert saved == ["pending", "completed"]


def test_the_analysis_waits_for_the_transcript_redaction():
    steps: list[str] = []

    async def redact() -> None:
        await asyncio.sleep(0.01)
        steps.append("redacted")

    async def run() -> None:
        steps.append("analyzed")

    async def scenario() -> None:
        await session_runtime._analyze_call(
            SimpleNamespace(
                is_transcript_written=True,
                transcript_redaction_close=asyncio.create_task(redact()),
                analysis=SimpleNamespace(run=run),
            )
        )

    asyncio.run(scenario())
    assert steps == ["redacted", "analyzed"]


def test_a_transcript_still_being_written_is_never_analyzed(monkeypatch, voice_persistence):
    ctx = _FakeJobContext()
    saved: list[str] = []

    async def save(_self, analysis) -> None:
        saved.append(analysis["status"])

    async def scenario() -> None:
        writing = asyncio.Event()

        async def hang() -> None:
            writing.set()
            await asyncio.sleep(60)

        async def run_pipeline(session) -> None:
            session.realtime_transcript = SimpleNamespace(aclose=hang)

        monkeypatch.setattr(session_runtime, "run_pipeline_session", run_pipeline)
        call = asyncio.create_task(
            run_session(ctx, _claims(), _settings(analysis={"enabled": True}))
        )
        await asyncio.wait_for(writing.wait(), timeout=10)
        call.cancel()
        await asyncio.gather(call, return_exceptions=True)
        await ctx.shutdown_callbacks[-1]()

    monkeypatch.setattr(CallAnalysis, "_save", save)
    asyncio.run(scenario())
    assert saved == ["pending", "failed"]


def test_a_teardown_cut_off_before_the_transcript_marks_the_analysis_failed(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    saved: list[str] = []

    async def save(_self, analysis) -> None:
        saved.append(analysis["status"])

    async def hang(_session) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(CallAnalysis, "_save", save)
    monkeypatch.setattr(session_runtime, "_finish", hang)
    monkeypatch.setattr(session_runtime, "FINISH_TIMEOUT_SECONDS", 0.01)

    asyncio.run(run_session(ctx, _claims(), _settings(analysis={"enabled": True})))

    asyncio.run(ctx.shutdown_callbacks[-1]())
    assert saved == ["failed"]


def test_a_pipeline_call_warms_the_speech_provider_and_chat_graph_at_start(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(run_session(ctx, _claims(), _settings()))

    assert sorted(voice_persistence.warm_ups) == ["chat graph", "tts"]


def test_elevenlabs_pipeline_tts_streams_from_the_in_process_provider(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(
                tts={"provider": "elevenlabs", "model": "eleven_multilingual_v2"}
            ),
        )
    )

    [session] = fake_session.instances
    tts_engine = session.options["tts"]
    assert isinstance(tts_engine, LiteLLMTTS)
    provider = tts_engine._stream_synthesize.__self__
    assert tts_engine._stream_synthesize == provider.stream_synthesize
    assert tts_engine._synthesize_speech == provider.synthesize


def test_a_provider_without_streaming_keeps_the_whole_sentence_synthesis(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(tts={"provider": "googlegemini", "model": "gemini-2.5-flash-preview-tts"}),
        )
    )

    [session] = fake_session.instances
    assert session.options["tts"]._stream_synthesize is None


def test_configured_skills_are_published_when_the_call_starts(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(
        run_session(ctx, _claims(), _settings(skills=["demo-skill", "  "]))
    )

    [skill] = _of_type(_payloads(ctx), "skill.call")
    assert skill["skill"] == "demo-skill"


def test_saved_preemptive_generation_setting_enables_the_livekit_option(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(run_session(ctx, _claims(), _settings(preemptiveGeneration=True)))

    [session] = fake_session.instances
    assert session.options["turn_handling"]["preemptive_generation"] == {
        "enabled": True,
        "preemptive_tts": True,
    }


def test_pipeline_asks_before_starting_the_recording(monkeypatch, voice_persistence):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    started = []

    async def fake_start(*_args, **_kwargs):
        started.append(True)
        return None

    monkeypatch.setattr(session_runtime, "start_recording", fake_start)

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(callRecording=True, callRecordingConsentRequired=True),
        )
    )

    [session] = fake_session.instances
    assert started == []
    assert session.started["record"] is False
    [said] = session.said
    assert said[0] == RECORDING_REQUEST
    events = _payloads(ctx)
    assert any(
        event["type"] == "consent.state"
        and event["purpose"] == "audio_recording"
        and event["decision"] == "expired"
        for event in events
    )


def test_waiver_records_after_the_agent_session_starts(
    monkeypatch, voice_persistence, tmp_path
):
    ctx = _FakeJobContext()
    ctx.session_directory = tmp_path
    claims = _claims()
    (tmp_path / session_runtime.recording_filename(claims)).write_bytes(b"ogg")
    fake_session = _fake_agent_session(monkeypatch)
    started_with: list[object] = []

    async def fake_start(agent_session, path, _claims, _settings, _grant, *_rest):
        started_with.append(agent_session)
        agent_session.calls.append("record")
        ctx.room.handlers["participant_disconnected"](ctx.caller)
        return SimpleNamespace(
            path=path,
            started_at=datetime.now(UTC),
            stop=noop,
        )

    async def noop(*_args, **_kwargs):
        return None

    async def uploaded(*_args, **_kwargs):
        return True

    monkeypatch.setattr(session_runtime, "start_recording", fake_start)
    monkeypatch.setattr(
        session_runtime, "write_recording_status", lambda *_args, **_kwargs: True
    )
    monkeypatch.setattr(session_runtime, "upload_raw_recording", uploaded)
    monkeypatch.setattr(session_runtime, "finalize_recording", noop)

    asyncio.run(
        asyncio.wait_for(run_session(ctx, claims, _settings(callRecording=True)), 5)
    )

    [session] = fake_session.instances
    notice = session_runtime.recording_announcement({})
    assert session.calls[0] == "start"
    assert started_with == [session]
    assert session.said[0][0] == notice
    assert session.calls.index(f"played:{notice}") < session.calls.index("record")


def test_a_waived_call_left_during_the_notice_never_starts_recording(
    monkeypatch, voice_persistence, tmp_path
):
    ctx = _FakeJobContext()
    ctx.session_directory = tmp_path
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    started: list[object] = []

    async def fake_start(agent_session, *_args):
        started.append(agent_session)
        return None

    monkeypatch.setattr(session_runtime, "start_recording", fake_start)
    monkeypatch.setattr(
        session_runtime, "write_recording_status", lambda *_args, **_kwargs: True
    )

    asyncio.run(
        asyncio.wait_for(run_session(ctx, _claims(), _settings(callRecording=True)), 5)
    )

    assert started == []


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"callRecording": True, "callRecordingConsentRequired": True}, False),
        ({"callRecording": False, "callRecordingConsentRequired": True}, True),
    ],
)
def test_preemptive_generation_is_off_only_while_consent_starts_pending(
    monkeypatch, voice_persistence, overrides, expected
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(preemptiveGeneration=True, **overrides),
        )
    )

    [session] = fake_session.instances
    assert (
        session.options["turn_handling"]["preemptive_generation"]["enabled"]
        is expected
    )


@pytest.mark.parametrize(
    ("model", "env", "expected"),
    [
        ("scribe_v2_realtime", {}, (0.55, 0.55)),
        ("scribe_v1", {}, (0.4, 0.4)),
        (
            "scribe_v1",
            {
                "VOICE_VAD_MIN_SILENCE_SECONDS_BATCH": "0.5",
                "VOICE_ENDPOINTING_MIN_DELAY_SECONDS_BATCH": "0.6",
            },
            (0.5, 0.6),
        ),
        (
            "scribe_v2_realtime",
            {"VOICE_VAD_MIN_SILENCE_SECONDS_STREAMING": "soon"},
            (0.55, 0.55),
        ),
    ],
)
def test_turn_end_waits_follow_the_stt_mode_and_its_env_override(
    monkeypatch, voice_persistence, model, env, expected
):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    streams = model == "scribe_v2_realtime"
    monkeypatch.setattr(
        session_runtime,
        "build_stt",
        lambda **_kwargs: elevenlabs.STT(api_key="eleven-key") if streams else object(),
    )
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(stt={"provider": "elevenlabs", "model": model}),
        )
    )

    [session] = fake_session.instances
    vad_silence, min_delay = expected
    assert ctx.proc.userdata["vad"].options == {"min_silence_duration": vad_silence}
    assert session.options["turn_handling"]["endpointing"] == {
        "min_delay": min_delay,
        "max_delay": 3.0,
    }


def test_a_consent_start_failure_still_finishes_the_call_as_failed(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch)

    async def fail(_self) -> None:
        raise RuntimeError("consent store is down")

    monkeypatch.setattr(session_runtime.VoiceConsentService, "begin", fail)

    asyncio.run(run_session(ctx, _claims(), _settings()))

    assert fake_session.instances == []
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.failed is True
    assert ctx.deleted_rooms == 1


def test_human_first_stays_silent_until_the_caller_speaks(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    [session] = fake_session.instances
    assert session.said == []
    assert session.calls == ["start", "aclose"]
    events = _payloads(ctx)
    assert _of_type(events, "transcript.final") == []
    assert _of_type(events, "session.closed")[0]["code"] == WS_CLOSE_NORMAL
    assert voice_persistence.lifecycles[0].failed is False
    assert ctx.deleted_rooms == 1


@pytest.mark.parametrize(
    ("overrides", "expected_code", "expected_close_code"),
    [
        (
            {"stt": {"provider": "", "model": "scribe_v1"}},
            ERROR_CODE_INVALID_CONFIG,
            WS_CLOSE_BAD_CONFIG,
        ),
        (
            {"llm": {"provider": "", "model": "gpt-4o-mini"}},
            ERROR_CODE_INVALID_CONFIG,
            WS_CLOSE_BAD_CONFIG,
        ),
    ],
)
def test_configuration_problem_closes_before_connecting(
    monkeypatch,
    voice_persistence,
    overrides,
    expected_code,
    expected_close_code,
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(run_session(ctx, _claims(), _settings(**overrides)))

    assert fake_session.instances == []
    assert ctx.connected == []
    assert ctx.participant_requests == []
    assert len(ctx.shutdowns) == 1
    assert ctx.deleted_rooms == 1
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is True
    events = _payloads(ctx)
    [error] = _of_type(events, "error")
    assert error["code"] == expected_code
    [closed] = _of_type(events, "session.closed")
    assert closed["reason"] == "error"
    assert closed["code"] == expected_close_code
    assert events[-1] is closed


def test_toggle_without_a_credential_runs_on_the_platform_path(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(
                tts={
                    "provider": "openai",
                    "model": "tts-1",
                    "isByokEnabled": True,
                    "credentialName": None,
                }
            ),
        )
    )

    [session] = fake_session.instances
    assert session.calls == ["start", "say", "aclose"]
    assert ctx.shutdowns == []
    assert ctx.connected == [{"auto_subscribe": AutoSubscribe.AUDIO_ONLY}]


def test_streaming_stt_credential_failure_closes_with_the_credentials_code(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))

    def fail(*_args, **_kwargs):
        raise RuntimeError("vault is down")

    monkeypatch.setattr(stt_adapter, "resolve_credentials", fail)

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(
                stt={
                    "provider": "elevenlabs",
                    "model": "scribe_v2_realtime",
                    "credentialName": "caller-stt-key",
                }
            ),
        )
    )

    assert fake_session.instances == []
    events = _payloads(ctx)
    [error] = _of_type(events, "error")
    assert error["code"] == ERROR_CODE_CREDENTIALS_UNAVAILABLE
    [closed] = _of_type(events, "session.closed")
    assert closed["code"] == WS_CLOSE_FORBIDDEN
    assert voice_persistence.lifecycles[0].failed is True


def test_caller_transcript_and_provider_error_events_are_published(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["agent_state_changed"](
            SimpleNamespace(old_state="idle", new_state="listening")
        )
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=False, transcript="hel")
        )
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="  hello there  ")
        )
        session.handlers["error"](SimpleNamespace(source=object(), error=RuntimeError("STT down")))
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(run_session(ctx, _claims(), _settings()))

    events = _payloads(ctx)
    assert _of_type(events, "session.state") == []
    transcripts = _of_type(events, "transcript.final")
    assert sorted((event["role"], event["text"]) for event in transcripts) == [
        ("assistant", "Hi Alice from Acme."),
        ("user", "hello there"),
    ]
    [interim] = _of_type(events, "transcript.interim")
    assert interim["role"] == "user"
    assert interim["text"] == "hel"
    [error] = _of_type(events, "error")
    assert error["code"] == ERROR_CODE_UPSTREAM
    assert error["message"] == "STT down"
    assert _of_type(events, "session.closed")[0]["code"] == WS_CLOSE_NORMAL
    assert voice_persistence.lifecycles[0].failed is True
    assert ctx.deleted_rooms == 1


def test_user_state_events_publish_processing_before_the_reply(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["agent_state_changed"](
            SimpleNamespace(old_state="idle", new_state="listening")
        )
        session.handlers["user_state_changed"](
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        session.handlers["user_state_changed"](
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(old_state="listening", new_state="thinking")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(old_state="thinking", new_state="speaking")
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(run_session(ctx, _claims(), _settings()))

    states = [
        (event["state"], event["previousState"])
        for event in _of_type(_payloads(ctx), "session.state")
    ]
    assert states == [
        ("processing", "listening"),
        ("speaking", "processing"),
    ]


def test_join_failure_marks_the_conversation_failed_and_deletes_the_room(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    async def connect(**_kwargs) -> None:
        raise RuntimeError("token rejected")

    ctx.connect = connect

    with pytest.raises(RuntimeError, match="token rejected"):
        asyncio.run(run_session(ctx, _claims(), _settings()))

    events = _payloads(ctx)
    [error] = _of_type(events, "error")
    assert error["code"] == ERROR_CODE_UPSTREAM
    [closed] = _of_type(events, "session.closed")
    assert closed["reason"] == "error"
    assert closed["code"] == WS_CLOSE_UPSTREAM_FAILURE
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is True
    assert ctx.deleted_rooms == 1


def test_caller_that_never_joins_is_torn_down_after_the_join_timeout(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch)

    async def never_joins(*_args, **_kwargs):
        await asyncio.Event().wait()

    ctx.wait_for_participant = never_joins
    monkeypatch.setattr(session_runtime, "CALLER_JOIN_TIMEOUT_SECONDS", 0.01)

    asyncio.run(run_session(ctx, _claims(), _settings()))

    assert fake_session.instances == []
    assert ctx.shutdowns == ["caller did not join"]
    assert ctx.deleted_rooms == 1
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is True
    events = _payloads(ctx)
    [error] = _of_type(events, "error")
    assert error["code"] == ERROR_CODE_UPSTREAM
    [closed] = _of_type(events, "session.closed")
    assert closed["reason"] == "error"
    assert closed["code"] == WS_CLOSE_UPSTREAM_FAILURE


def test_caller_leaving_before_the_session_starts_skips_the_agent_session(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch)

    async def leaves_while_joining(*, identity):
        assert identity == f"user-{USER_ID}"
        ctx.room.handlers["participant_disconnected"](ctx.caller)
        return ctx.caller

    ctx.wait_for_participant = leaves_while_joining

    asyncio.run(run_session(ctx, _claims(), _settings()))

    assert fake_session.instances == []
    assert ctx.shutdowns == []
    assert ctx.deleted_rooms == 1
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "participant_disconnected"
    assert closed["code"] == WS_CLOSE_NORMAL


def test_caller_leaving_during_the_session_start_cancels_it(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    async def hang_up_during_start(_fake):
        ctx.room.handlers["participant_disconnected"](ctx.caller)
        await asyncio.Event().wait()

    fake_session = _fake_agent_session(monkeypatch, on_start=hang_up_during_start)

    asyncio.run(run_session(ctx, _claims(), _settings()))

    [instance] = fake_session.instances
    assert instance.calls == ["start", "aclose"]
    assert instance.closed is True
    assert ctx.deleted_rooms == 1
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "participant_disconnected"
    assert closed["code"] == WS_CLOSE_NORMAL


def test_other_participants_leaving_does_not_end_the_call(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(_session) -> None:
        ctx.room.handlers["participant_disconnected"](
            SimpleNamespace(identity="someone-else")
        )
        assert not _of_type(_payloads(ctx), "session.closed")
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "participant_disconnected"
    assert ctx.shutdowns == []
    assert voice_persistence.lifecycles[0].failed is False
    assert ctx.deleted_rooms == 1


def test_call_stops_at_the_maximum_duration(monkeypatch, voice_persistence):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch)
    monkeypatch.setattr(session_runtime, "MAX_CALL_DURATION_SECONDS", 0.01)

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    [instance] = fake_session.instances
    assert instance.calls == ["start", "aclose"]
    assert ctx.deleted_rooms == 1
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "max_duration"
    assert closed["code"] == WS_CLOSE_NORMAL


def test_literal_end_words_do_not_end_the_call_without_a_tool(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="hang up")
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    fake_session = _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(firstSpeaker="human", introduction=""),
        )
    )

    [session] = fake_session.instances
    assert session.audio_toggles == []
    assert session.said == []
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.end_reason == "participant_disconnected"
    assert ctx.deleted_rooms == 1


def test_a_successful_end_tool_call_closes_the_call(monkeypatch, voice_persistence):
    monkeypatch.setattr(session_runtime, "END_CALL_MAX_WAIT_SECONDS", 0.02)
    ctx = _FakeJobContext()
    holder = _capture_voice_session(monkeypatch)

    def on_start(_session) -> None:
        _control_tool_call(holder["session"], "end_call")

    fake_session = _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _settings(firstSpeaker="human", introduction=""),
        )
    )

    [session] = fake_session.instances
    assert session.started["agent"].__class__.__name__ == "Agent"
    assert session.audio_toggles == []
    assert session.interrupted == []
    assert session.said == []
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    assert lifecycle.end_reason == "agent_ended_call"
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "agent_ended_call"
    assert closed["code"] == WS_CLOSE_NORMAL
    assert ctx.deleted_rooms == 1


def test_a_fast_close_teardown_survives_entrypoint_cancellation(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    opened = asyncio.Event()
    release = asyncio.Event()
    finished: list[str] = []
    notifications: list = []
    holder = _capture_voice_session(monkeypatch)

    async def notify(claims) -> None:
        notifications.append(claims)

    monkeypatch.setattr(session_runtime, "notify_transcript_webhook_ready", notify)

    def on_start(_session) -> None:
        holder["session"].mark_closed("user_initiated")

    fake_session = _fake_agent_session(monkeypatch, on_start=on_start)

    async def slow_close(self) -> None:
        opened.set()
        await release.wait()
        finished.append("aclose")
        self.closed = True

    fake_session.aclose = slow_close

    async def scenario() -> None:
        call = asyncio.create_task(
            run_session(
                ctx,
                _claims(),
                _settings(firstSpeaker="human", introduction=""),
            )
        )
        await asyncio.wait_for(opened.wait(), timeout=2)
        assert ctx.deleted_rooms == 1
        call.cancel()
        await asyncio.gather(call, return_exceptions=True)
        assert finished == []
        release.set()
        await asyncio.wait_for(ctx.shutdown_callbacks[-1](), timeout=2)

    asyncio.run(scenario())

    assert finished == ["aclose"]
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    assert lifecycle.end_reason == "user_initiated"
    assert ctx.deleted_rooms == 1
    assert len(notifications) == 1


def test_an_idle_call_ends_with_inactivity(monkeypatch, voice_persistence):
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.02)
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch)

    asyncio.run(
        asyncio.wait_for(
            run_session(
                ctx,
                _claims(),
                _settings(firstSpeaker="human", introduction=""),
            ),
            timeout=2,
        )
    )

    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    assert lifecycle.end_reason == "inactivity"
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "inactivity"
    assert closed["code"] == WS_CLOSE_NORMAL
    assert ctx.deleted_rooms == 1


def test_a_barged_in_turn_with_interrupted_assistant_speech_ends_with_no_response(
    monkeypatch,
):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.02)
    events = VoiceSessionEvents("conversation-1", publish=lambda _payload: None)
    session = session_runtime.VoiceSession(
        ctx=None,
        claims=_claims(),
        agent_settings={},
        started_at=0.0,
        events=events,
        lifecycle=None,
        caller_identity="caller",
    )
    session.agent_session = SimpleNamespace(current_agent="primary-agent")

    async def run() -> None:
        session.call_controller.start()
        session.on_agent_state_changed(
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        await asyncio.sleep(0.005)
        session.on_user_state_changed(
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        session.on_agent_state_changed(
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        session.on_assistant_speech("partial answer", True)
        session.on_user_state_changed(
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=True, transcript="what is my order")
        )
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert session.close_reason == "no_response"


def test_a_timed_hold_expires_and_speaks_the_resume_notice(
    monkeypatch, voice_persistence
):
    monkeypatch.setattr(call_control, "MAX_HOLD_SECONDS", 0.02)
    ctx = _FakeJobContext()
    holder = _capture_voice_session(monkeypatch)

    async def on_start(_session) -> None:
        _control_tool_call(holder["session"], "hold_call", {"duration_seconds": 120})
        await asyncio.sleep(0.06)
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    fake_session = _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(
        asyncio.wait_for(
            run_session(
                ctx,
                _claims(),
                _settings(firstSpeaker="human", introduction=""),
            ),
            timeout=2,
        )
    )

    [session] = fake_session.instances
    assert session.said == [(session_runtime.HOLD_RESUMED_NOTICE, False)]


def test_a_caller_turn_without_a_reply_ends_with_no_response(
    monkeypatch, voice_persistence
):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 1.0)
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["user_state_changed"](
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        session.handlers["user_state_changed"](
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="what is my order")
        )

    _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(
        asyncio.wait_for(
            run_session(
                ctx,
                _claims(),
                _settings(firstSpeaker="human", introduction=""),
            ),
            timeout=2,
        )
    )

    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    assert lifecycle.end_reason == "no_response"
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "no_response"
    assert closed["code"] == WS_CLOSE_NORMAL
    assert ctx.deleted_rooms == 1


def test_a_held_call_ignores_silence_timeouts_and_cleans_up_on_hang_up(
    monkeypatch, voice_persistence
):
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.01)
    ctx = _FakeJobContext()
    holder = _capture_voice_session(monkeypatch)

    async def on_start(_session) -> None:
        _control_tool_call(holder["session"], "hold_call", {"duration_seconds": 120})

        async def hang_up() -> None:
            await asyncio.sleep(0.05)
            ctx.room.handlers["participant_disconnected"](ctx.caller)

        asyncio.create_task(hang_up())

    fake_session = _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(
        asyncio.wait_for(
            run_session(
                ctx,
                _claims(),
                _settings(firstSpeaker="human", introduction=""),
            ),
            timeout=2,
        )
    )

    [session] = fake_session.instances
    assert session.audio_toggles == [False]
    assert session.interrupted == [True]
    assert session.said == []
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    assert lifecycle.end_reason == "participant_disconnected"
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "participant_disconnected"
    assert closed["code"] == WS_CLOSE_NORMAL
    assert ctx.deleted_rooms == 1


def _call_control_session():
    published: list[dict] = []
    toggles: list[bool] = []
    interrupted: list[bool] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    session = session_runtime.VoiceSession(
        ctx=None,
        claims=_claims(),
        agent_settings={},
        started_at=0.0,
        events=events,
        lifecycle=None,
        caller_identity="caller",
    )
    session.agent_session = SimpleNamespace(
        current_agent="primary-agent",
        output=SimpleNamespace(set_audio_enabled=toggles.append),
        interrupt=lambda *, force=False: interrupted.append(force),
        say=lambda *_args, **_kwargs: None,
    )
    return session, published, toggles, interrupted


def _user_state(session, old_state: str, new_state: str) -> None:
    session.on_user_state_changed(
        SimpleNamespace(old_state=old_state, new_state=new_state)
    )


def _final_transcript(session, text: str) -> None:
    session.on_user_input_transcribed(
        SimpleNamespace(is_final=True, transcript=text)
    )


def test_streaming_final_segments_do_not_end_on_a_negated_phrase():
    session, _published, _toggles, _interrupted = _call_control_session()
    session.call_controller.start()

    async def run() -> None:
        _user_state(session, "listening", "speaking")
        _final_transcript(session, "don't")
        _final_transcript(session, "hang up")
        _user_state(session, "speaking", "listening")
        assert session.call_controller.ended is False
        assert session.close_reason == ""
        session.call_controller.cancel()

    asyncio.run(run())


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("hold", "my order"),
        ("should I", "hang up"),
    ],
)
def test_streaming_final_segments_do_not_hold_on_a_partial_phrase(first, second):
    session, _published, _toggles, _interrupted = _call_control_session()

    async def run() -> None:
        _user_state(session, "listening", "speaking")
        _final_transcript(session, first)
        _final_transcript(session, second)
        _user_state(session, "speaking", "listening")
        assert session.call_controller.held is False
        assert session.call_controller.ended is False
        session.call_controller.cancel()

    asyncio.run(run())


def test_a_successful_end_tool_call_requests_the_end_once():
    session, _published, _toggles, _interrupted = _call_control_session()

    async def run() -> None:
        session.events.tool_call(
            {"tool_call_id": "end-1", "name": "end_call", "args": {}}
        )
        assert session.end_call_requested is False
        session.events.tool_call(
            {
                "tool_call_id": "end-1",
                "name": "end_call",
                "args": {},
                "status": "success",
            }
        )
        assert session.end_call_requested is True
        first_task = session.end_call_task
        session.events.tool_call(
            {
                "tool_call_id": "end-1",
                "name": "end_call",
                "args": {},
                "status": "success",
            }
        )
        assert session.end_call_task is first_task
        session.cancel_end_call()

    asyncio.run(run())


def test_a_successful_hold_tool_call_starts_the_timed_hold():
    session, _published, toggles, interrupted = _call_control_session()

    async def run() -> None:
        _control_tool_call(session, "hold_call", {"duration_seconds": 120})
        assert session.call_controller.held is True
        assert session.call_controller.hold_duration_seconds == 120.0
        session.call_controller.cancel()
        await asyncio.sleep(0)

    asyncio.run(run())

    assert toggles == [False]
    assert interrupted == [True]


def test_hold_and_end_tools_are_ignored_while_recording_consent_is_pending():
    session, _published, toggles, interrupted = _call_control_session()
    session.consent_gate = SimpleNamespace(awaiting=True)

    async def run() -> None:
        _control_tool_call(session, "hold_call", {}, call_id="hold-1")
        _control_tool_call(session, "end_call", {}, call_id="end-1")
        assert session.call_controller.held is False
        assert session.call_controller.ended is False
        assert session.end_call_requested is False
        assert toggles == []
        assert interrupted == []

    asyncio.run(run())


def test_a_hold_works_after_recording_consent_resolves():
    session, _published, toggles, interrupted = _call_control_session()
    session.consent_gate = SimpleNamespace(awaiting=False)

    async def run() -> None:
        _control_tool_call(session, "hold_call", {})
        assert session.call_controller.held is True
        session.call_controller.cancel()
        await asyncio.sleep(0)

    asyncio.run(run())

    assert toggles == [False]
    assert interrupted == [True]


def test_hung_teardown_still_signals_the_webhook_and_does_not_hold_the_job_process(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(
        monkeypatch, on_start=_disconnect_on_start(ctx)
    )
    notifications = []

    async def notify(claims) -> None:
        notifications.append(claims)

    monkeypatch.setattr(session_runtime, "notify_transcript_webhook_ready", notify)

    async def hang(_self) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(fake_session, "aclose", hang)
    monkeypatch.setattr(session_runtime, "FINISH_TIMEOUT_SECONDS", 0.01)

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    assert ctx.deleted_rooms == 1
    assert len(notifications) == 1


def test_completed_teardown_signals_the_webhook_exactly_once(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    notifications = []

    async def notify(claims) -> None:
        notifications.append(claims)

    monkeypatch.setattr(session_runtime, "notify_transcript_webhook_ready", notify)

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    assert len(notifications) == 1
    assert ctx.deleted_rooms == 1


def test_hung_room_deletion_does_not_hold_the_job_process(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(
        monkeypatch, on_start=_disconnect_on_start(ctx)
    )

    async def hang(_self) -> None:
        await asyncio.Event().wait()

    async def hang_delete() -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(fake_session, "aclose", hang)
    monkeypatch.setattr(ctx, "delete_room", hang_delete)
    monkeypatch.setattr(session_runtime, "FINISH_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(session_runtime, "DELETE_ROOM_TIMEOUT_SECONDS", 0.01)

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    assert ctx.deleted_rooms == 0


def test_call_refreshes_its_heartbeat_while_it_waits(monkeypatch, voice_persistence):
    ctx = _FakeJobContext()
    monkeypatch.setattr(session_runtime, "USAGE_FLUSH_INTERVAL_SECONDS", 0.01)

    async def on_start(_session) -> None:
        async def hang_up() -> None:
            await asyncio.sleep(0.05)
            ctx.room.handlers["participant_disconnected"](ctx.caller)

        asyncio.create_task(hang_up())

    _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.touches >= 1
    assert lifecycle.calls == 1
    assert lifecycle.failed is False
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "participant_disconnected"


def test_wait_for_disconnect_flushes_usage_and_touches_on_the_interval(monkeypatch):
    class _Recorder:
        def __init__(self) -> None:
            self.flushes = 0

        async def flush(self) -> None:
            self.flushes += 1

    class _Lifecycle:
        def __init__(self) -> None:
            self.touches = 0

        async def touch(self) -> None:
            self.touches += 1

    class _FakeVoiceSession:
        def __init__(self) -> None:
            self.realtime_usage = _Recorder()
            self.stt_usage = None
            self.started_at = asyncio.get_running_loop().time()
            self.claims = SimpleNamespace(conversation_id="conversation-1")
            self.disconnected = asyncio.Event()
            self.lifecycle = _Lifecycle()
            self.reasons: list[str] = []

        def mark_closed(self, reason: str) -> None:
            self.reasons.append(reason)
            self.disconnected.set()

    monkeypatch.setattr(session_runtime, "USAGE_FLUSH_INTERVAL_SECONDS", 0.01)

    async def run() -> _FakeVoiceSession:
        session = _FakeVoiceSession()
        task = asyncio.create_task(session_runtime._wait_for_disconnect(session))
        await asyncio.sleep(0.035)
        session.disconnected.set()
        await task
        return session

    session = asyncio.run(run())

    assert session.realtime_usage.flushes >= 1
    assert session.lifecycle.touches == session.realtime_usage.flushes
    assert session.reasons == []


def test_session_failure_closes_with_the_upstream_failure_code(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(
        monkeypatch,
        start_error=RuntimeError("room failure"),
    )

    asyncio.run(run_session(ctx, _claims(), _settings()))

    [session] = fake_session.instances
    assert session.closed is True
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "error"
    assert closed["code"] == WS_CLOSE_UPSTREAM_FAILURE
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is True
    assert ctx.deleted_rooms == 1


def test_repeated_disconnect_and_error_callbacks_close_and_persist_once(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        ctx.room.handlers["participant_disconnected"](ctx.caller)
        ctx.room.handlers["participant_disconnected"](ctx.caller)
        session.handlers["error"](
            SimpleNamespace(source=object(), error=RuntimeError("provider down"))
        )
        session.handlers["error"](
            SimpleNamespace(source=object(), error=RuntimeError("provider down"))
        )
        session.handlers["close"](
            SimpleNamespace(reason="job_shutdown", error=None)
        )

    _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    events = _payloads(ctx)
    assert len(_of_type(events, "session.closed")) == 1
    assert _of_type(events, "session.closed")[0]["reason"] == "participant_disconnected"
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is True
    assert ctx.deleted_rooms == 1


# ---------------------------------------------------------------------------
# Adapter turn lifecycle
# ---------------------------------------------------------------------------


def _chat_context(*messages: tuple[str, str]) -> llm.ChatContext:
    context = llm.ChatContext.empty()
    for role, content in messages:
        context.add_message(role=role, content=content)
    return context


class _RecordingBridge:
    def __init__(self, replies: dict[str, list[str]]) -> None:
        self.replies = replies
        self.transcripts: list[str] = []

    async def stream_turn(self, transcript: str, **kwargs):
        self.transcripts.append(transcript)
        for text in self.replies[transcript]:
            yield VoiceTurnFrame(kind="delta", text=text)
        yield VoiceTurnFrame(kind="done")


def test_two_turns_use_the_latest_utterance_and_the_engine_history_stays_out():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    bridge = _RecordingBridge(
        {
            "first question": ["First ", "answer."],
            "second question": ["Second answer."],
        }
    )
    adapter = VoiceEngineLLM(bridge=bridge, model="m", provider="p", events=events)
    chat_ctx = _chat_context(("user", "old question"), ("assistant", "old answer"))

    async def run() -> tuple[list[str], list[str]]:
        chat_ctx.add_message(role="user", content="first question")
        first = [chunk.delta.content async for chunk in adapter.chat(chat_ctx=chat_ctx)]
        chat_ctx.add_message(role="assistant", content="First answer.")
        chat_ctx.add_message(role="user", content="second question")
        second = [chunk.delta.content async for chunk in adapter.chat(chat_ctx=chat_ctx)]
        await events.aclose()
        return first, second

    first, second = asyncio.run(run())

    assert bridge.transcripts == ["first question", "second question"]
    assert first == ["First ", "answer."]
    assert second == ["Second answer."]
    finals = [
        event
        for event in _of_type(published, "transcript.final")
        if event["role"] == "assistant"
    ]
    assert [event["text"] for event in finals] == ["First answer.", "Second answer."]
    assert [event["turnId"] for event in finals] == [1, 2]
    turn_timings = [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]
    assert [event["interrupted"] for event in turn_timings] == [False, False]


def test_barge_in_cancels_the_turn_and_the_next_turn_starts_clean():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    blocked = asyncio.Event()
    cancelled = asyncio.Event()

    class _BargeInBridge:
        def __init__(self) -> None:
            self.calls = 0
            self.persisted: list[tuple[str, str]] = []

        async def stream_turn(self, transcript: str, **kwargs):
            self.calls += 1
            if self.calls == 1:
                try:
                    yield VoiceTurnFrame(kind="delta", text="Half an ans")
                    blocked.set()
                    await asyncio.sleep(30)
                except asyncio.CancelledError:
                    cancelled.set()
                    raise
            else:
                yield VoiceTurnFrame(kind="delta", text="Full answer.")
            yield VoiceTurnFrame(kind="done")

        async def interrupt_turn(self, transcript: str, reply: str, **kwargs) -> None:
            self.persisted.append((transcript, reply))

    bridge = _BargeInBridge()
    adapter = VoiceEngineLLM(bridge=bridge, model="m", provider="p", events=events)
    chat_ctx = _chat_context(("user", "first question"))

    async def run():
        stream = adapter.chat(chat_ctx=chat_ctx)
        first_chunk = await stream.__anext__()
        await asyncio.wait_for(blocked.wait(), timeout=2)
        events.state("speaking")
        await stream.aclose()
        chat_ctx.add_message(role="user", content="second question")
        second = [chunk async for chunk in adapter.chat(chat_ctx=chat_ctx)]
        await events.aclose()
        return first_chunk, second

    first_chunk, second = asyncio.run(run())

    assert first_chunk.delta.content == "Half an ans"
    assert second[0].delta.content == "Full answer."
    assert cancelled.is_set()
    assert bridge.persisted == [("first question", "Half an ans")]
    finals = [
        event
        for event in _of_type(published, "transcript.final")
        if event["role"] == "assistant"
    ]
    assert [(event["turnId"], event["text"]) for event in finals] == [(2, "Full answer.")]
    turn_timings = [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]
    assert [event["interrupted"] for event in turn_timings] == [True, False]


def test_cancelled_turn_before_audio_leaves_no_history():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    blocked = asyncio.Event()

    class _SilentBridge:
        def __init__(self) -> None:
            self.persisted: list[tuple[str, str]] = []

        async def stream_turn(self, transcript: str, **kwargs):
            yield VoiceTurnFrame(kind="delta", text="Half an ans")
            blocked.set()
            await asyncio.sleep(30)

        async def interrupt_turn(self, transcript: str, reply: str, **kwargs) -> None:
            self.persisted.append((transcript, reply))

    bridge = _SilentBridge()
    adapter = VoiceEngineLLM(bridge=bridge, model="m", provider="p", events=events)
    chat_ctx = _chat_context(("user", "first question"))

    async def run():
        stream = adapter.chat(chat_ctx=chat_ctx)
        await stream.__anext__()
        await asyncio.wait_for(blocked.wait(), timeout=2)
        await stream.aclose()
        await events.aclose()

    asyncio.run(run())

    assert bridge.persisted == [("first question", "")]
    assert not [
        event for event in _of_type(published, "timing") if event["stage"] == "turn"
    ]


def test_engine_tool_and_error_frames_are_reported_once_per_turn():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    livekit_tool_runs: list[str] = []

    class _FramesBridge:
        def __init__(self) -> None:
            self.calls = 0

        async def stream_turn(self, transcript: str, **kwargs):
            self.calls += 1
            yield VoiceTurnFrame(kind="tool_call", payload={"name": "demo_lookup"})
            yield VoiceTurnFrame(
                kind="error",
                text="The chat engine could not complete this turn.",
            )
            yield VoiceTurnFrame(kind="delta", text="Sorry, I could not finish that answer.")
            yield VoiceTurnFrame(kind="done")

    class _LiveKitTool:
        async def __call__(self) -> None:
            livekit_tool_runs.append("executed")

    bridge = _FramesBridge()
    adapter = VoiceEngineLLM(bridge=bridge, model="m", provider="p", events=events)

    async def run():
        chat_ctx = _chat_context(("user", "do the thing"))
        chunks = [
            chunk
            async for chunk in adapter.chat(chat_ctx=chat_ctx, tools=[_LiveKitTool()])
        ]
        await events.aclose()
        return chunks

    chunks = asyncio.run(run())

    assert bridge.calls == 1
    assert livekit_tool_runs == []
    assert [chunk.delta.content for chunk in chunks] == [
        "Sorry, I could not finish that answer."
    ]
    [tool_event] = _of_type(published, "tool.call")
    assert tool_event["tool"] == {"name": "demo_lookup"}
    assert tool_event["turnId"] == 1
    [error] = _of_type(published, "error")
    assert error["code"] == ERROR_CODE_UPSTREAM
    assert error["message"] == "The chat engine could not complete this turn."
    [final] = [
        event
        for event in _of_type(published, "transcript.final")
        if event["role"] == "assistant"
    ]
    assert final["text"] == "Sorry, I could not finish that answer."


class _ConsentGateStub:
    def __init__(self, reply: str = "I am Ava.") -> None:
        self.awaiting = True
        self.reply = reply
        self.transcripts: list[str] = []

    async def handle_turn(self, transcript: str) -> str | None:
        self.transcripts.append(transcript)
        if not self.awaiting:
            return None
        self.awaiting = False
        return self.reply


def test_the_consent_answer_never_reaches_the_chat_engine_or_a_turn():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    bridge = _RecordingBridge({"yes": ["Not the consent reply."]})
    gate = _ConsentGateStub(reply="I am Ava.")
    adapter = VoiceEngineLLM(
        bridge=bridge, model="m", provider="p", events=events, gate=gate
    )

    async def run() -> list[str | None]:
        chat_ctx = _chat_context(("user", "yes"))
        return [
            chunk.delta.content async for chunk in adapter.chat(chat_ctx=chat_ctx)
        ]

    chunks = asyncio.run(run())

    assert chunks == ["I am Ava."]
    assert gate.transcripts == ["yes"]
    assert bridge.transcripts == []
    assert _of_type(published, "timing") == []
    assert _of_type(published, "transcript.final") == []


def test_only_the_utterance_after_the_decision_reaches_the_chat_engine():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    bridge = _RecordingBridge(
        {"yes": ["Not the consent reply."], "what is the price": ["Ten dollars."]}
    )
    gate = _ConsentGateStub(reply="I am Ava.")
    adapter = VoiceEngineLLM(
        bridge=bridge, model="m", provider="p", events=events, gate=gate
    )

    async def run() -> tuple[list[str | None], list[str | None]]:
        chat_ctx = _chat_context(("user", "yes"))
        first = [
            chunk.delta.content async for chunk in adapter.chat(chat_ctx=chat_ctx)
        ]
        chat_ctx.add_message(role="assistant", content="I am Ava.")
        chat_ctx.add_message(role="user", content="what is the price")
        second = [
            chunk.delta.content async for chunk in adapter.chat(chat_ctx=chat_ctx)
        ]
        await events.aclose()
        return first, second

    first, second = asyncio.run(run())

    assert first == ["I am Ava."]
    assert second == ["Ten dollars."]
    assert bridge.transcripts == ["what is the price"]


def test_an_interim_transcript_does_not_warm_the_prefetch_while_consent_is_pending():
    prefetched: list[str] = []
    session = session_runtime.VoiceSession(
        ctx=None,
        claims=_claims(),
        agent_settings={},
        started_at=0.0,
        events=VoiceSessionEvents("conversation-1", publish=lambda _event: None),
        lifecycle=None,
        caller_identity="caller",
        knowledge_prefetcher=SimpleNamespace(
            prefetch=prefetched.append,
            start_turn=lambda: None,
        ),
        consent_gate=SimpleNamespace(awaiting=True),
    )

    session.on_user_input_transcribed(
        SimpleNamespace(is_final=False, transcript="what is the refund")
    )

    assert prefetched == []


# ---------------------------------------------------------------------------
# Human takeover recovery
# ---------------------------------------------------------------------------


class _FakeAgent:
    def __init__(self) -> None:
        self.current_agent = "primary-agent"
        self.updated_agents: list[object] = []
        self.said: list[tuple[str, bool]] = []

    def update_agent(self, agent) -> None:
        self.current_agent = agent
        self.updated_agents.append(agent)

    def say(self, text: str, *, add_to_chat_ctx: bool = True):
        self.said.append((text, add_to_chat_ctx))
        return None


class _ConnectedEscalation:
    def __init__(self) -> None:
        self.is_connected = True
        self.ended = 0

    async def human_left(self) -> bool:
        self.ended += 1
        self.is_connected = False
        return True


def _passive_session():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    session = session_runtime.VoiceSession(
        ctx=None,
        claims=_claims(),
        agent_settings={},
        started_at=0.0,
        events=events,
        lifecycle=None,
        caller_identity="caller",
    )
    agent = _FakeAgent()
    session.agent_session = agent
    session.escalation = _ConnectedEscalation()
    return session, agent, published


def test_a_ringing_escalation_disables_voice_commands_and_silence_timeouts(monkeypatch):
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.01)
    session, _agent, _published = _passive_session()
    session.escalation = SimpleNamespace(is_transferring=True, is_connected=False)

    async def run() -> None:
        session.call_controller.start()
        _control_tool_call(session, "end_call", {}, call_id="end-1")
        _control_tool_call(session, "hold_call", {}, call_id="hold-1")
        session.on_user_state_changed(
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        session.on_user_state_changed(
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        await asyncio.sleep(0.04)
        assert session.close_reason == ""
        assert session.call_controller.held is False
        assert session.end_call_requested is False

    asyncio.run(run())


def test_call_control_passive_check_survives_an_unstarted_agent_session():
    session, _agent, _published = _passive_session()

    class _UnstartedAgentSession:
        @property
        def current_agent(self):
            raise RuntimeError("VoiceAgent isn't running")

    session.agent_session = _UnstartedAgentSession()
    session.escalation = None

    assert session._agent_is_passive() is False


def test_human_left_while_held_cancels_the_hold_before_speaking():
    session, agent, _published = _passive_session()

    async def run() -> None:
        _control_tool_call(session, "hold_call", {"duration_seconds": 300})
        session.enter_passive_mode()
        await session.human_left(reason="participant_disconnected")
        session.call_controller.cancel()

    asyncio.run(run())

    assert session.call_controller.held is False
    assert agent.said == [(session_runtime.HUMAN_LEFT_MESSAGE, False)]


def test_passive_handoff_disables_voice_commands_and_silence_timeouts(monkeypatch):
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.01)
    session, _agent, _published = _passive_session()

    async def run() -> None:
        session.enter_passive_mode()
        _control_tool_call(session, "end_call", {}, call_id="end-1")
        _control_tool_call(session, "hold_call", {}, call_id="hold-1")
        session.on_user_state_changed(
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        session.on_user_state_changed(
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        assert session.close_reason == ""
        assert session.call_controller.held is False
        assert session.end_call_requested is False
        await asyncio.sleep(0.04)
        assert session.close_reason == ""
        await session.human_left(reason="participant_disconnected")
        await asyncio.sleep(0.04)

    asyncio.run(run())

    assert session.close_reason == "inactivity"


def test_enter_passive_mode_marks_transferred_and_human_left_resumes_agent():
    session, agent, published = _passive_session()

    async def run() -> None:
        session.enter_passive_mode()
        assert agent.current_agent.__class__.__name__ == "PassiveAgent"
        assert session.pre_passive_agent == "primary-agent"
        timer = session.human_handoff_task
        await session.human_left(reason="participant_disconnected")
        if timer is not None:
            await asyncio.gather(timer, return_exceptions=True)

    asyncio.run(run())

    assert agent.updated_agents[-1] == "primary-agent"
    assert session.escalation.ended == 1
    assert session.pre_passive_agent is None
    assert agent.said[-1] == (session_runtime.HUMAN_LEFT_MESSAGE, False)
    states = [
        event["state"]
        for event in _of_type(published, "session.state")
    ]
    assert states == ["transferred", "listening"]


def test_max_human_handoff_timer_resumes_the_agent(monkeypatch):
    monkeypatch.setattr(session_runtime, "HUMAN_HANDOFF_MAX_SECONDS", 0.01)
    session, agent, published = _passive_session()

    async def run() -> None:
        session.enter_passive_mode()
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert session.escalation.ended == 1
    assert agent.updated_agents[-1] == "primary-agent"
    assert agent.said[-1] == (session_runtime.HUMAN_LEFT_MESSAGE, False)
    states = [
        event["state"]
        for event in _of_type(published, "session.state")
    ]
    assert "transferred" in states
    assert "listening" in states


def test_human_participant_disconnect_restores_the_agent_during_a_call(
    monkeypatch, voice_persistence
):
    instances: list = []

    class _FakeCoordinator:
        def __init__(self, session) -> None:
            self._session = session
            self.is_connected = True
            self.active = False
            self.settings = SimpleNamespace(active=False, rules=[])
            self.suppresses_reply = False
            self.ended = 0
            session.pre_passive_agent = "primary-agent"
            instances.append(self)

        def release_reply_suppression(self) -> None:
            return None

        async def human_left(self) -> bool:
            self.ended += 1
            self.is_connected = False
            return True

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(session_runtime, "TransferCoordinator", _FakeCoordinator)
    ctx = _FakeJobContext()

    async def on_start(_session) -> None:
        ctx.room.handlers["participant_disconnected"](
            SimpleNamespace(identity="human-transfer-1")
        )
        await asyncio.sleep(0)
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    fake_session = _fake_agent_session(monkeypatch, on_start=on_start)

    asyncio.run(run_session(ctx, _claims(), _settings(firstSpeaker="human")))

    assert len(instances) == 1
    assert instances[0].ended == 1
    [agent_session] = fake_session.instances
    assert agent_session.current_agent == "primary-agent"
    assert agent_session.said[-1] == (session_runtime.HUMAN_LEFT_MESSAGE, False)
    events = _payloads(ctx)
    assert "listening" in [
        event["state"]
        for event in _of_type(events, "session.state")
    ]
    [closed] = _of_type(events, "session.closed")
    assert closed["reason"] == "participant_disconnected"


def test_adapter_publishes_handover_expired_and_reask_events():
    published: list[dict] = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)
    from_identity = {"id": "flow-primary"}
    to_identity = {"id": "flow-manager"}

    class _HandoverBridge:
        async def stream_turn(self, transcript: str, **kwargs):
            yield VoiceTurnFrame(
                kind="handover_reask",
                payload={
                    "requestId": "request-1",
                    "from": from_identity,
                    "to": to_identity,
                    "attempt": 1,
                    "question": "May I bring in the manager?",
                },
            )
            yield VoiceTurnFrame(
                kind="handover_expired",
                payload={
                    "requestId": "request-2",
                    "from": from_identity,
                    "to": to_identity,
                },
            )
            yield VoiceTurnFrame(kind="delta", text="Okay.")
            yield VoiceTurnFrame(kind="done")

    adapter = VoiceEngineLLM(
        bridge=_HandoverBridge(), model="m", provider="p", events=events
    )

    async def run() -> list[str | None]:
        return [
            chunk.delta.content
            async for chunk in adapter.chat(chat_ctx=_chat_context(("user", "hello")))
        ]

    chunks = asyncio.run(run())

    assert chunks == ["Okay."]
    reask = _of_type(published, "handover.reask")
    expired = _of_type(published, "handover.expired")
    assert len(reask) == 1
    assert reask[0]["requestId"] == "request-1"
    assert reask[0]["attempt"] == 1
    assert reask[0]["question"] == "May I bring in the manager?"
    assert len(expired) == 1
    assert expired[0]["requestId"] == "request-2"


# ---------------------------------------------------------------------------
# Spoken-style prompt
# ---------------------------------------------------------------------------


def test_spoken_style_guidance_is_added_once_and_forbids_markdown():
    settings = _settings()

    request = build_voice_llm_request(_claims(), settings, "hello")
    prompt = request.voice_system_prompt

    assert prompt == f"Goal:\nHelp the caller.\n\n{SPOKEN_STYLE_GUIDANCE}"
    assert prompt.count(SPOKEN_STYLE_GUIDANCE) == 1
    assert "No Markdown or formatting" in prompt

    already_composed = _settings(
        persona={"systemPrompt": f"Goal:\nHelp the caller.\n\n{SPOKEN_STYLE_GUIDANCE}"}
    )
    request = build_voice_llm_request(_claims(), already_composed, "hello")
    assert request.voice_system_prompt.count(SPOKEN_STYLE_GUIDANCE) == 1

    guidance_only = _settings(persona={"systemPrompt": ""})
    request = build_voice_llm_request(_claims(), guidance_only, "hello")
    assert request.voice_system_prompt == SPOKEN_STYLE_GUIDANCE


class _WithdrawalConsent:
    audio_granted = True

    def __init__(self):
        self.seen = []

    def begin_withdrawal(self, transcript):
        self.seen.append(transcript)
        return False


def _interim_transcript(session, text: str) -> None:
    session.on_user_input_transcribed(
        SimpleNamespace(is_final=False, transcript=text)
    )


def _agent_state(session, old_state: str, new_state: str) -> None:
    session.on_agent_state_changed(
        SimpleNamespace(old_state=old_state, new_state=new_state)
    )


@pytest.mark.parametrize(
    ("engine", "interim"),
    [
        (session_runtime.ENGINE_REALTIME, ""),
        (session_runtime.ENGINE_PIPELINE, "stop recording"),
    ],
)
def test_an_interim_after_end_of_speech_keeps_consent_checks_and_timeouts(
    monkeypatch, engine, interim
):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.02)
    session, _published, _toggles, _interrupted = _call_control_session()
    session.engine = engine
    session.consent = _WithdrawalConsent()

    async def run() -> None:
        _user_state(session, "listening", "speaking")
        _user_state(session, "speaking", "listening")
        _interim_transcript(session, interim)
        _final_transcript(session, "stop recording")
        assert session.consent.seen == ["stop recording"]
        assert session.call_controller.caller_speaking is False
        await asyncio.sleep(0.08)

    asyncio.run(run())

    assert session.close_reason == "no_response"


def test_speech_cut_off_by_a_realtime_hold_is_still_redacted():
    session, _published, _toggles, _interrupted = _call_control_session()
    session.engine = session_runtime.ENGINE_REALTIME
    windows: list[str] = []
    session.recording_redaction_batcher = SimpleNamespace(
        add_window=lambda _start, _end, text: windows.append(text)
    )
    session.recording_redaction_active = True
    session.recording_started_at = 0.0

    def assistant_item(text: str, created_at: float) -> None:
        session.on_conversation_item_added(
            SimpleNamespace(
                item=llm.ChatMessage(
                    role="assistant",
                    content=[text],
                    interrupted=True,
                    created_at=created_at,
                )
            )
        )

    async def run() -> None:
        _agent_state(session, "listening", "speaking")
        reply_started = time.time()
        session.events.tool_call(
            {
                "name": "hold_call",
                "tool_call_id": "hold-1",
                "status": "success",
                "args": {"duration_seconds": 60},
            }
        )
        assert session.call_controller.held is True
        _agent_state(session, "speaking", "listening")
        assistant_item("One moment.", reply_started)
        assistant_item("Your card number is 4111 1111 1111 1111.", reply_started)
        assistant_item("A reply the caller never heard.", time.time() + 1)
        session.call_controller.cancel()

    asyncio.run(run())

    assert windows == ["One moment.", "Your card number is 4111 1111 1111 1111."]


def test_a_late_transcript_of_the_hold_request_keeps_the_call_on_hold():
    session, _published, toggles, _interrupted = _call_control_session()

    async def run() -> None:
        _user_state(session, "listening", "speaking")
        _user_state(session, "speaking", "listening")
        session.events.tool_call(
            {
                "name": "hold_call",
                "tool_call_id": "hold-1",
                "status": "success",
                "args": {},
            }
        )
        _interim_transcript(session, "Can you hold on a minute")
        session.on_user_input_transcribed(
            SimpleNamespace(transcript="Can you hold on a minute?", is_final=True)
        )
        assert session.call_controller.held is True
        assert toggles == [False]

        _user_state(session, "listening", "speaking")
        assert session.call_controller.held is False
        assert toggles == [False, True]
        session.call_controller.cancel()

    asyncio.run(run())
