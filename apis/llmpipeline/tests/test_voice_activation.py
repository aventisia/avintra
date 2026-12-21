"""Handover greeting activation and caller-turn gating tests without providers."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from livekit.agents import llm
from livekit.agents.types import NOT_GIVEN

from voice_agent.activation import (
    ACTIVATION_DIRECTION_FORWARD,
    ACTIVATION_DIRECTION_RETURN,
    ACTIVATION_DONE,
    ACTIVATION_FAILED,
    ACTIVATION_GREETING,
    ACTIVATION_PENDING,
    AgentActivation,
    activation_direction,
    greeting_instruction,
)
from voice_agent.agent_switch import (
    ENGINE_PIPELINE,
    ENGINE_REALTIME,
    clear_pipeline_kickoff,
    start_pipeline_kickoff,
)
from voice_agent.chat_bridge import VoiceTurnFrame
from voice_agent.events import VoiceSessionEvents
from voice_agent.handover import AGENT_ROLE_MANAGER, AGENT_ROLE_PRIMARY
from voice_agent.llm_adapter import VoiceEngineLLM
from voice_agent.realtime_adapters import provider_auto_answers
from voice_agent.session_runtime import VoiceSession

from .voice_test_helpers import voice_claims


def _identity(role: str) -> dict:
    if role == AGENT_ROLE_PRIMARY:
        return {
            "id": "flow-primary",
            "name": "Support Agent",
            "versionId": "version-primary",
            "role": role,
            "depth": 0,
        }
    return {
        "id": "flow-manager",
        "name": "Billing Manager",
        "versionId": "version-manager",
        "role": role,
        "depth": 1,
    }


def _activation(
    *,
    role: str = AGENT_ROLE_MANAGER,
    instruction: str = "Greet the caller.",
) -> AgentActivation:
    identity = _identity(role)
    return AgentActivation(
        request_id="request-1",
        direction=activation_direction(identity),
        identity=identity,
        settings={"agentName": identity["name"]},
        instruction=instruction,
    )


class _PlayHandle:
    def __init__(self, events: list[str] | None = None, *, block: bool = False) -> None:
        self._events = events
        self._block = block

    async def wait_for_playout(self) -> None:
        if self._events is not None:
            self._events.append("playout")
        if self._block:
            await asyncio.Event().wait()


class _FakeEngine:
    def __init__(self, events: list[str], *, fail_generate: bool = False) -> None:
        self.events = events
        self.fail_generate = fail_generate

    def skip_next_user_persist(self) -> None:
        self.events.append("skip_persist")

    def set_kickoff_instruction(self, instruction: str) -> None:
        self.events.append(f"kickoff:{instruction}")

    def clear_kickoff(self) -> None:
        self.events.append("clear_kickoff")


class _FakeAgentSession:
    def __init__(
        self,
        events: list[str],
        *,
        engine: _FakeEngine | None = None,
        handle_block: bool = False,
    ) -> None:
        self.events = events
        self.engine = engine
        self.handle_block = handle_block
        self.reply_kwargs: list[dict] = []
        self.llm = None

    def generate_reply(self, **kwargs):
        self.events.append("generate_reply")
        self.reply_kwargs.append(kwargs)
        if self.engine is not None and self.engine.fail_generate:
            raise RuntimeError("greeting failed")
        return _PlayHandle(self.events, block=self.handle_block)


def _pipeline_activation_session(events: list[str], *, block: bool = False):
    session = object.__new__(VoiceSession)
    engine = _FakeEngine(events)
    session.engine = ENGINE_PIPELINE
    session.claims = SimpleNamespace(conversation_id="conversation-1")
    session.agent_session = _FakeAgentSession(
        events, engine=engine, handle_block=block
    )
    activation = _activation()
    session.activation = activation
    plan = SimpleNamespace(
        engine=ENGINE_PIPELINE,
        pipeline=SimpleNamespace(engine=engine),
    )
    return session, engine, activation, plan


def test_activation_greeting_instruction_forwards_and_welcomes_back():
    manager = _identity(AGENT_ROLE_MANAGER)
    primary = _identity(AGENT_ROLE_PRIMARY)
    settings = {
        "agentName": "Billing Manager",
        "persona": {"systemPrompt": "You are a billing specialist."},
    }

    forward = greeting_instruction(settings, direction=activation_direction(manager))
    back = greeting_instruction(
        {"agentName": "Support Agent"},
        direction=activation_direction(primary),
    )

    assert activation_direction(manager) == ACTIVATION_DIRECTION_FORWARD
    assert activation_direction(primary) == ACTIVATION_DIRECTION_RETURN
    assert "Billing Manager" in forward
    assert "billing specialist" in forward
    assert "Do not answer the caller's previous request" in forward
    assert "primary agent again" in back
    assert "welcome the caller back" in back


def test_activation_claims_one_greeting_and_releases_the_gate():
    activation = _activation()

    assert activation.status == ACTIVATION_PENDING
    assert activation.active is True
    assert activation.ready.is_set() is False
    assert activation.mark_started() is True
    assert activation.status == ACTIVATION_GREETING
    assert activation.mark_started() is False

    activation.defer_transcript("  hello   there ")
    assert activation.deferred_transcript == "hello there"

    activation.mark_finished(ACTIVATION_DONE)

    assert activation.status == ACTIVATION_DONE
    assert activation.greeting_done is True
    assert activation.active is False
    assert activation.ready.is_set() is True


def test_activation_failure_releases_the_gate_without_claiming_done():
    activation = _activation()

    activation.mark_finished(ACTIVATION_FAILED)

    assert activation.status == ACTIVATION_FAILED
    assert activation.greeting_done is False
    assert activation.active is False
    assert activation.ready.is_set() is True


def test_wait_for_activation_blocks_until_the_greeting_finishes():
    session = object.__new__(VoiceSession)
    activation = _activation()
    session.activation = activation

    async def run() -> None:
        waiter = asyncio.create_task(session.wait_for_activation())
        await asyncio.sleep(0)
        assert waiter.done() is False

        activation.mark_finished(ACTIVATION_DONE)
        await asyncio.wait_for(waiter, timeout=1.0)
        await asyncio.wait_for(session.wait_for_activation(), timeout=1.0)

        session.activation = None
        await asyncio.wait_for(session.wait_for_activation(), timeout=1.0)

    asyncio.run(run())


def test_pipeline_greeting_sets_and_clears_a_synthetic_kickoff_turn():
    events: list[str] = []
    session, engine, activation, plan = _pipeline_activation_session(events)

    asyncio.run(VoiceSession._run_activation(session, plan, activation))

    assert events == [
        "skip_persist",
        "kickoff:Greet the caller.",
        "generate_reply",
        "playout",
        "clear_kickoff",
    ]
    assert session.agent_session.reply_kwargs == [{}]
    assert activation.status == ACTIVATION_DONE
    assert activation.greeting_done is True
    assert activation.ready.is_set() is True
    assert engine.fail_generate is False


def test_pipeline_greeting_failure_still_clears_the_kickoff_flags():
    events: list[str] = []
    session, engine, activation, plan = _pipeline_activation_session(events)
    engine.fail_generate = True

    asyncio.run(VoiceSession._run_activation(session, plan, activation))

    assert events == [
        "skip_persist",
        "kickoff:Greet the caller.",
        "generate_reply",
        "clear_kickoff",
    ]
    assert activation.status == ACTIVATION_FAILED
    assert activation.ready.is_set() is True


def test_cancelled_pipeline_greeting_still_clears_the_kickoff_flags():
    async def run() -> None:
        events: list[str] = []
        session, _engine, activation, plan = _pipeline_activation_session(
            events, block=True
        )
        task = asyncio.create_task(
            VoiceSession._run_activation(session, plan, activation)
        )
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert events == [
            "skip_persist",
            "kickoff:Greet the caller.",
            "generate_reply",
            "playout",
        ]

        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert events[-1] == "clear_kickoff"
        assert activation.status == ACTIVATION_FAILED
        assert activation.ready.is_set() is True

    asyncio.run(run())


class _FakeBridge:
    def __init__(self, order: list[str]) -> None:
        self.order = order
        self.calls: list[tuple[str, bool | None, str | None]] = []

    async def stream_turn(
        self,
        transcript: str,
        *,
        persist_user_message: bool | None = None,
        turn_instruction: str | None = None,
    ):
        self.order.append("bridge")
        self.calls.append((transcript, persist_user_message, turn_instruction))
        yield VoiceTurnFrame(kind="delta", text="Hello.")
        yield VoiceTurnFrame(kind="done", payload=True)


def _chat_context() -> llm.ChatContext:
    context = llm.ChatContext.empty()
    context.add_message(role="user", content="hello there")
    return context


def _run_adapter(adapter: VoiceEngineLLM) -> list[llm.ChatChunk]:
    async def run():
        stream = adapter.chat(chat_ctx=_chat_context())
        return [chunk async for chunk in stream]

    return asyncio.run(run())


def test_start_pipeline_kickoff_persists_one_turn_without_a_caller_row():
    order: list[str] = []
    bridge = _FakeBridge(order)
    adapter = VoiceEngineLLM(bridge=bridge, model="m", provider="p")
    start_pipeline_kickoff(adapter, "Greet the caller.")

    _run_adapter(adapter)
    _run_adapter(adapter)

    assert bridge.calls == [
        ("hello there", False, "Greet the caller."),
        ("hello there", None, None),
    ]


def test_clear_kickoff_drops_an_unused_greeting_before_the_next_caller_turn():
    order: list[str] = []
    bridge = _FakeBridge(order)
    adapter = VoiceEngineLLM(bridge=bridge, model="m", provider="p")
    start_pipeline_kickoff(adapter, "Greet the caller.")
    clear_pipeline_kickoff(adapter)

    chunks = _run_adapter(adapter)

    assert [chunk.delta.content for chunk in chunks] == ["Hello."]
    assert bridge.calls == [("hello there", None, None)]


def test_pipeline_caller_turn_waits_for_activation_but_a_kickoff_does_not():
    order: list[str] = []
    bridge = _FakeBridge(order)

    async def wait_for_activation() -> None:
        order.append("gate")

    adapter = VoiceEngineLLM(
        bridge=bridge,
        model="m",
        provider="p",
        wait_for_activation=wait_for_activation,
    )

    _run_adapter(adapter)
    adapter.set_kickoff_instruction("Greet the caller.")
    _run_adapter(adapter)

    assert order == ["gate", "bridge", "bridge"]
    assert bridge.calls == [
        ("hello there", None, None),
        ("hello there", None, "Greet the caller."),
    ]


class _RealtimeModel:
    def __init__(self, turn_detection: bool) -> None:
        self.capabilities = SimpleNamespace(turn_detection=turn_detection)


def test_provider_auto_answers_reads_the_realtime_capability():
    assert provider_auto_answers(_RealtimeModel(True)) is True
    assert provider_auto_answers(_RealtimeModel(False)) is False
    assert provider_auto_answers(SimpleNamespace()) is False
    assert provider_auto_answers(None) is False


def test_realtime_auto_answer_resolution_prefers_the_active_agent_model():
    session = object.__new__(VoiceSession)
    session.engine = ENGINE_REALTIME
    session.agent_session = SimpleNamespace(
        current_agent=SimpleNamespace(llm=NOT_GIVEN),
        llm=_RealtimeModel(True),
    )

    assert session._realtime_provider_auto_answers() is True

    session.agent_session.current_agent = SimpleNamespace(
        llm=_RealtimeModel(False)
    )
    assert session._realtime_provider_auto_answers() is False

    session.agent_session.current_agent = SimpleNamespace(llm=NOT_GIVEN)
    assert session._realtime_provider_auto_answers() is True


class _RealtimeAgentSession:
    def __init__(self, model: _RealtimeModel, replies: list[dict]) -> None:
        self.llm = model
        self.current_agent = SimpleNamespace(llm=model)
        self.replies = replies

    def generate_reply(self, **kwargs):
        self.replies.append(kwargs)
        return _PlayHandle()


def _realtime_activation_session(auto_answers: bool):
    published: list[dict] = []
    replies: list[dict] = []
    model = _RealtimeModel(auto_answers)
    session = VoiceSession(
        ctx=None,
        claims=voice_claims(),
        agent_settings={},
        started_at=0.0,
        events=VoiceSessionEvents("conversation-1", publish=published.append),
        lifecycle=None,
        caller_identity="caller",
        engine=ENGINE_REALTIME,
    )
    session.agent_session = _RealtimeAgentSession(model, replies)
    activation = _activation()
    session.activation = activation
    plan = SimpleNamespace(engine=ENGINE_REALTIME)
    return session, activation, plan, published, replies


def test_provider_auto_answer_realtime_records_the_caller_turn_without_replay():
    session, activation, plan, published, replies = _realtime_activation_session(True)

    session.on_user_input_transcribed(
        SimpleNamespace(is_final=True, transcript="I need a refund")
    )

    assert activation.deferred_transcript is None
    assert session.realtime_turn_id is not None
    assert [
        event["text"]
        for event in published
        if event["type"] == "transcript.final" and event["role"] == "user"
    ] == ["I need a refund"]

    asyncio.run(VoiceSession._run_activation(session, plan, activation))

    assert replies == [{"instructions": "Greet the caller."}]
    assert activation.status == ACTIVATION_DONE


def test_fallback_realtime_defers_a_caller_turn_and_replays_it_once():
    session, activation, plan, published, replies = _realtime_activation_session(False)

    session.on_user_input_transcribed(
        SimpleNamespace(is_final=True, transcript="I need a refund")
    )

    assert activation.deferred_transcript == "I need a refund"
    assert session.realtime_turn_id is None
    assert [
        event["text"]
        for event in published
        if event["type"] == "transcript.final" and event["role"] == "user"
    ] == ["I need a refund"]

    asyncio.run(VoiceSession._run_activation(session, plan, activation))

    assert replies == [{"instructions": "Greet the caller."}, {}]
    assert activation.deferred_transcript is None
    assert activation.status == ACTIVATION_DONE


def test_schedule_switch_rejects_a_second_concurrent_handover():
    async def run() -> None:
        session = object.__new__(VoiceSession)
        session.claims = SimpleNamespace(conversation_id="conversation-1")
        blocker = asyncio.Event()
        existing = asyncio.create_task(blocker.wait())
        session.handover_task = existing
        session.handover_switching = False
        session.activation = None
        closed: list[object] = []

        async def close_plan(plan) -> None:
            closed.append(plan)

        session._close_plan = close_plan
        session._log_background_failure = lambda _task: None

        second = SimpleNamespace(request_id="second")
        session.schedule_switch(second)
        await asyncio.sleep(0)
        await asyncio.sleep(0)

        assert closed == [second]
        assert session.handover_task is existing
        assert existing.done() is False

        existing.cancel()
        await asyncio.gather(existing, return_exceptions=True)

    asyncio.run(run())


def test_handover_in_progress_tracks_the_active_activation():
    session = object.__new__(VoiceSession)
    session.handover_switching = False
    session.handover_task = None
    session.activation = _activation()

    assert session.handover_in_progress() is True

    session.activation.mark_finished(ACTIVATION_DONE)
    assert session.handover_in_progress() is False
