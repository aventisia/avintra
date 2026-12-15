"""Live manager switch tests: engine matrix, turn-end waits, and pipeline runner.

Every case runs without a LiveKit room or provider: the session and runtimes are
small fakes, so a switch can be inspected at each step of the matrix.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_handover_switch.py -q
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from livekit.agents import llm

from app.features.langgraph.services.handover_confirmation import (
    new_pending_handover,
)
from voice_agent import session_runtime
from voice_agent.agent_switch import (
    ENGINE_PIPELINE,
    ENGINE_REALTIME,
    close_pipeline_runtime,
    realtime_in_place,
    realtime_model_key,
    switch_agent,
    turn_end_waits,
    wait_for_handoff,
    wait_for_turn_end,
)
from voice_agent.chat_bridge import VoiceTurnFrame
from voice_agent.handover import (
    HANDOVER_FALLBACK_APOLOGY,
    ManagerHandover,
)
from voice_agent.session_runtime import PipelineHandoverRunner, VoiceSession


async def _noop() -> None:
    return None


class _FakeAgent:
    def __init__(self) -> None:
        self.id = "active-agent"
        self.chat_ctx = None
        self.tts = None
        self.options: list[dict] = []
        self.instructions: list[str] = []
        self.tools: list[list] = []

    def update_options(self, **kwargs) -> None:
        self.options.append(kwargs)

    async def update_instructions(self, instructions: str) -> None:
        self.instructions.append(instructions)

    async def update_tools(self, tools: list) -> None:
        self.tools.append(tools)


class _FakeSession:
    def __init__(self) -> None:
        self.current_agent = _FakeAgent()
        self.installed: list[object] = []
        self.replies: list[str] = []
        self.session_options: list[dict] = []
        self._started = False
        self._update_activity_atask = None

    def update_agent(self, agent: object) -> None:
        self.installed.append(agent)
        self.current_agent = agent

    def generate_reply(self, *, instructions: str | None = None):
        self.replies.append(instructions)
        return None

    def update_options(self, **kwargs) -> None:
        self.session_options.append(kwargs)


class _FakeEngine:
    def __init__(self) -> None:
        self.bridges: list[tuple[object, str | None, str | None]] = []
        self.skipped_persist = 0
        self.kickoffs: list[str] = []

    async def set_bridge(self, bridge, *, model=None, provider=None) -> None:
        self.bridges.append((bridge, model, provider))

    def skip_next_user_persist(self) -> None:
        self.skipped_persist += 1

    def set_kickoff_instruction(self, instruction: str) -> None:
        self.kickoffs.append(instruction)


class _FakeVad:
    def __init__(self) -> None:
        self.silences: list[float] = []

    def update_options(self, *, min_silence_duration: float) -> None:
        self.silences.append(min_silence_duration)


class _FakeClosable:
    def __init__(self, calls: list[str], name: str) -> None:
        self._calls = calls
        self._name = name

    async def aclose(self) -> None:
        self._calls.append(self._name)


class _FakeModel:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    async def aclose(self) -> None:
        self._calls.append("model")


def _pipeline_runtime(**overrides):
    runtime = SimpleNamespace(
        engine=_FakeEngine(),
        bridge=SimpleNamespace(),
        stt=object(),
        tts=object(),
        vad=_FakeVad(),
        stt_usage=None,
        tts_warm_up=None,
        vad_silence=0.4,
        min_endpointing_delay=0.4,
        llm_model="manager-model",
        llm_provider="manager-provider",
    )
    for key, value in overrides.items():
        setattr(runtime, key, value)
    return runtime


def _realtime_runtime(calls: list[str] | None = None):
    return SimpleNamespace(
        model=_FakeModel(calls if calls is not None else []),
        instructions="manager instructions",
        tools=[],
        knowledge=None,
        transcript=None,
        usage=None,
    )


def test_realtime_in_place_only_reuses_the_same_model_and_voice():
    same = {
        "engineMode": "realtime",
        "realtime": {"provider": "openai", "model": "gpt-realtime", "credentialName": "c"},
        "ttsVoice": {"voice": "alloy", "speed": 1},
        "persona": {"systemPrompt": "one"},
    }
    other_persona = {**same, "persona": {"systemPrompt": "two"}}
    other_voice = {**same, "ttsVoice": {"voice": "verse", "speed": 1}}
    other_model = {
        **same,
        "realtime": {"provider": "openai", "model": "gpt-realtime-mini", "credentialName": "c"},
    }

    assert realtime_in_place(same, other_persona) is True
    assert realtime_in_place(same, other_voice) is False
    assert realtime_in_place(same, other_model) is False
    assert realtime_model_key(same) != realtime_model_key(other_model)


def test_realtime_in_place_updates_the_live_agent_and_commits():
    calls: list[str] = []
    session = _FakeSession()
    runtime = _realtime_runtime(calls)

    async def commit() -> None:
        calls.append("commit")

    result = asyncio.run(
        switch_agent(
            session=session,
            current_engine=ENGINE_REALTIME,
            target_engine=ENGINE_REALTIME,
            realtime=runtime,
            in_place=True,
            commit=commit,
        )
    )

    assert result.in_place is True
    assert session.installed == []
    assert session.current_agent.instructions == ["manager instructions"]
    assert calls == ["commit", "model"]


def test_pipeline_in_place_swaps_models_bridge_and_endpointing_before_commit():
    order: list[str] = []
    session = _FakeSession()
    runtime = _pipeline_runtime()

    async def set_bridge(*_args, **_kwargs) -> None:
        order.append("bridge")

    runtime.engine.set_bridge = set_bridge

    async def commit() -> None:
        order.append("commit")

    result = asyncio.run(
        switch_agent(
            session=session,
            current_engine=ENGINE_PIPELINE,
            target_engine=ENGINE_PIPELINE,
            pipeline=runtime,
            in_place=True,
            kickoff="kickoff",
            commit=commit,
        )
    )

    assert result.in_place is True
    assert session.installed == []
    assert runtime.engine.skipped_persist == 1
    assert runtime.engine.kickoffs == ["kickoff"]
    assert session.replies == [None]
    assert session.current_agent.options == [
        {"stt": runtime.stt, "tts": runtime.tts}
    ]
    assert runtime.vad.silences == [0.4]
    assert session.session_options == [
        {"endpointing_opts": {"min_delay": 0.4, "max_delay": 3.0}}
    ]
    assert order == ["bridge", "commit"]


def test_cross_engine_pipeline_installs_a_new_agent_then_kicks_off():
    order: list[str] = []
    session = _FakeSession()
    runtime = _pipeline_runtime()

    async def commit() -> None:
        order.append("commit")

    def reply(*, instructions: str | None = None) -> None:
        order.append("reply")

    session.generate_reply = reply

    asyncio.run(
        switch_agent(
            session=session,
            current_engine=ENGINE_REALTIME,
            target_engine=ENGINE_PIPELINE,
            pipeline=runtime,
            kickoff="kickoff",
            commit=commit,
        )
    )

    assert len(session.installed) == 1
    agent = session.installed[0]
    assert agent.llm is runtime.engine
    assert agent.stt is runtime.stt
    assert agent.tts is runtime.tts
    assert agent.vad is runtime.vad
    assert runtime.engine.skipped_persist == 1
    assert runtime.engine.kickoffs == ["kickoff"]
    assert order == ["commit", "reply"]


def test_cross_engine_realtime_installs_a_new_agent_then_kicks_off():
    calls: list[str] = []
    session = _FakeSession()
    runtime = _realtime_runtime(calls)

    async def commit() -> None:
        calls.append("commit")

    asyncio.run(
        switch_agent(
            session=session,
            current_engine=ENGINE_PIPELINE,
            target_engine=ENGINE_REALTIME,
            realtime=runtime,
            kickoff="kickoff",
            commit=commit,
        )
    )

    assert len(session.installed) == 1
    assert session.installed[0].llm is runtime.model
    assert session.replies == ["kickoff"]
    assert calls == ["commit"]


def test_a_failed_install_runs_cleanup_and_keeps_the_call():
    calls: list[str] = []
    session = _FakeSession()
    runtime = _pipeline_runtime()

    def fail(_agent) -> None:
        raise RuntimeError("install failed")

    session.update_agent = fail

    async def cleanup() -> None:
        calls.append("cleanup")

    with pytest.raises(RuntimeError):
        asyncio.run(
            switch_agent(
                session=session,
                current_engine=ENGINE_REALTIME,
                target_engine=ENGINE_PIPELINE,
                pipeline=runtime,
                commit=lambda: None,
                cleanup=cleanup,
            )
        )

    assert calls == ["cleanup"]
    assert session.installed == []


def test_a_handoff_timeout_keeps_the_installed_runtime_open():
    async def scenario() -> None:
        calls: list[str] = []
        session = _FakeSession()
        session._started = True

        async def slow() -> None:
            await asyncio.sleep(5)

        def install(agent) -> None:
            session.installed.append(agent)
            session._update_activity_atask = asyncio.create_task(slow())

        session.update_agent = install
        runtime = _realtime_runtime(calls)

        async def cleanup() -> None:
            calls.append("cleanup")

        with pytest.raises(TimeoutError):
            await switch_agent(
                session=session,
                current_engine=ENGINE_PIPELINE,
                target_engine=ENGINE_REALTIME,
                realtime=runtime,
                commit=lambda: None,
                cleanup=cleanup,
                timeout=0.01,
            )

        assert len(session.installed) == 1
        assert calls == []
        task = session._update_activity_atask
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


def test_a_new_agent_inherits_the_active_agents_chat_context():
    from voice_agent.agent_switch import _new_pipeline_agent, _new_realtime_agent

    chat_ctx = llm.ChatContext()
    chat_ctx.add_message(role="user", content="I need a refund")
    session = SimpleNamespace(
        current_agent=SimpleNamespace(chat_ctx=chat_ctx),
        history=llm.ChatContext.empty(),
    )
    pipeline = _new_pipeline_agent(session, _pipeline_runtime())
    realtime = _new_realtime_agent(session, _realtime_runtime())

    for agent in (pipeline, realtime):
        [item] = agent.chat_ctx.items
        assert isinstance(item, llm.ChatMessage)
        assert item.text_content == "I need a refund"
    assert pipeline._turn_handling["turn_detection"] == "vad"
    assert realtime._turn_handling["turn_detection"] == "realtime_llm"


def test_wait_for_handoff_waits_the_activity_task_and_times_out():
    async def scenario() -> None:
        session = _FakeSession()

        async def slow() -> None:
            await asyncio.sleep(5)

        task = asyncio.create_task(slow())
        session._update_activity_atask = task
        with pytest.raises(TimeoutError):
            await wait_for_handoff(session, SimpleNamespace(id="manager"), timeout=0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


def test_wait_for_turn_end_calls_wait_for_idle_and_can_time_out():
    async def scenario() -> None:
        session = _FakeSession()
        idle = 0

        async def wait_for_idle() -> None:
            nonlocal idle
            idle += 1

        session.wait_for_idle = wait_for_idle
        await wait_for_turn_end(session, timeout=0.1)
        assert idle == 1

        async def never() -> None:
            await asyncio.sleep(5)

        session.wait_for_idle = never
        with pytest.raises(TimeoutError):
            await wait_for_turn_end(session, timeout=0.01)

    asyncio.run(scenario())


def test_turn_end_waits_default_to_the_stt_mode(monkeypatch):
    for name in (
        "VOICE_VAD_MIN_SILENCE_SECONDS_STREAMING",
        "VOICE_VAD_MIN_SILENCE_SECONDS_BATCH",
        "VOICE_ENDPOINTING_MIN_DELAY_SECONDS_STREAMING",
        "VOICE_ENDPOINTING_MIN_DELAY_SECONDS_BATCH",
    ):
        monkeypatch.delenv(name, raising=False)

    assert turn_end_waits(streaming=True) == (0.55, 0.55)
    assert turn_end_waits(streaming=False) == (0.4, 0.4)


def test_close_pipeline_runtime_releases_every_built_resource():
    calls: list[str] = []
    runtime = _pipeline_runtime(
        bridge=_FakeClosable(calls, "bridge"),
        stt=_FakeClosable(calls, "stt"),
        tts=_FakeClosable(calls, "tts"),
    )

    async def flush() -> None:
        calls.append("usage")

    runtime.stt_usage = SimpleNamespace(flush=flush)

    asyncio.run(close_pipeline_runtime(runtime))

    assert calls == ["bridge", "stt", "tts", "usage"]


class _StubHandover:
    def __init__(self, targets: dict[str, dict]) -> None:
        self._targets = targets
        self.pending = None
        self.active_identity = {"id": "flow-primary"}

    def resolve_target(self, target_id: str):
        target = self._targets.get(target_id)
        if target is None:
            return None
        return {"agentName": target["name"]}, target


class _StubSession:
    def __init__(self, handover: _StubHandover, plan) -> None:
        self.handover = handover
        self._plan = plan
        self.prepared: list[tuple] = []
        self.scheduled: list[object] = []
        self.claims = SimpleNamespace()
        self.failed: list[tuple] = []
        self.events = SimpleNamespace(
            handover_failed=lambda *args, **kwargs: self.failed.append(
                (args, kwargs)
            )
        )

    async def prepare_handover(
        self,
        target,
        reason,
        history,
        *,
        settings=None,
        request_id=None,
    ):
        self.prepared.append((target, reason, history, settings, request_id))
        return self._plan

    def schedule_switch(self, plan) -> None:
        self.scheduled.append(plan)


def _plan() -> SimpleNamespace:
    return SimpleNamespace(
        engine=ENGINE_REALTIME,
        request_id="request",
        from_identity={"id": "primary"},
        to_identity={"id": "flow-manager"},
        reason="billing",
    )


async def _history(_claims):
    return []


def _collect(runner: PipelineHandoverRunner, payload: dict) -> list[VoiceTurnFrame]:
    async def scenario():
        return [frame async for frame in runner.run(payload=payload, transcript="help")]

    return asyncio.run(scenario())


def test_pipeline_runner_schedules_the_confirmed_target(monkeypatch):
    target = {"id": "flow-manager", "name": "Billing Manager"}
    handover = _StubHandover({target["id"]: target})
    plan = _plan()
    session = _StubSession(handover, plan)
    monkeypatch.setattr(session_runtime, "load_call_history", _history)

    frames = _collect(
        PipelineHandoverRunner(session),
        {
            "requestId": "request",
            "to": target,
            "reason": "billing",
        },
    )

    assert frames == []
    assert session.scheduled == [plan]
    [(target, reason, history, settings, request_id)] = session.prepared
    assert target == {"agentName": "Billing Manager"}
    assert settings == {"agentName": "Billing Manager"}
    assert reason == "billing"
    assert history == []
    assert request_id == "request"


def test_pipeline_runner_falls_back_when_the_target_is_unknown(monkeypatch):
    handover = _StubHandover({})
    session = _StubSession(handover, _plan())
    monkeypatch.setattr(session_runtime, "load_call_history", _history)

    frames = _collect(
        PipelineHandoverRunner(session),
        {"to": {"id": "missing"}, "reason": "billing"},
    )

    assert [frame.kind for frame in frames] == ["error", "delta"]
    assert frames[-1].text == HANDOVER_FALLBACK_APOLOGY
    assert session.scheduled == []
    assert session.prepared == []
    assert len(session.failed) == 1
    (_, kwargs) = session.failed[0]
    assert kwargs["code"] == "manager_unavailable"


def test_pipeline_runner_falls_back_when_the_manager_cannot_be_prepared(monkeypatch):
    target = {"id": "flow-manager", "name": "Broken"}
    handover = _StubHandover({target["id"]: target})
    session = _StubSession(handover, None)
    monkeypatch.setattr(session_runtime, "load_call_history", _history)

    frames = _collect(
        PipelineHandoverRunner(session),
        {"to": target, "reason": "billing"},
    )

    assert [frame.kind for frame in frames] == ["error", "delta"]
    assert frames[-1].text == HANDOVER_FALLBACK_APOLOGY
    assert session.scheduled == []


def test_pipeline_runner_flushes_the_realtime_writer_before_loading_history(
    monkeypatch,
):
    target = {"id": "flow-manager", "name": "Billing Manager"}
    handover = _StubHandover({target["id"]: target})
    session = _StubSession(handover, _plan())
    order: list[str] = []

    async def fake_flush() -> None:
        order.append("flush")

    async def fake_history(_claims):
        order.append("history")
        return []

    session.realtime_transcript = SimpleNamespace(flush=fake_flush)
    monkeypatch.setattr(session_runtime, "load_call_history", fake_history)

    frames = _collect(
        PipelineHandoverRunner(session),
        {"requestId": "request", "to": target, "reason": "billing"},
    )

    assert frames == []
    assert order == ["flush", "history"]


def _delegate_session(chain: list[dict]) -> tuple[VoiceSession, ManagerHandover]:
    primary = {
        "agentId": "flow-primary",
        "agentVersionId": "version-primary",
        "agentName": "Support Agent",
        "flowId": "flow-primary",
        "flowVersionId": "version-primary",
        "managerChain": chain,
    }
    handover = ManagerHandover(SimpleNamespace(), primary)
    session = object.__new__(VoiceSession)
    session.handover = handover
    session.agent_session = SimpleNamespace()
    session.escalation = None
    session.handover_question_captured = False
    session.handover_switching = False
    return session, handover


def test_delegate_records_a_pending_request_and_never_switches():
    manager = {"flowId": "flow-manager", "agentName": "Billing Manager"}
    session, handover = _delegate_session([manager])

    result = asyncio.run(VoiceSession.delegate(session, "flow-manager", "billing"))

    assert result.startswith("HANDOVER_CONFIRMATION_REQUIRED")
    assert "Billing Manager" in result
    pending = handover.pending
    assert pending is not None
    assert pending.target["id"] == "flow-manager"
    assert pending.from_identity["id"] == "flow-primary"
    assert pending.reason == "billing"
    assert handover.active_index == 0


def test_delegate_repeats_the_pending_question_instead_of_a_second_request():
    manager = {"flowId": "flow-manager", "agentName": "Billing Manager"}
    session, handover = _delegate_session([manager])
    asyncio.run(VoiceSession.delegate(session, "flow-manager", "billing"))

    result = asyncio.run(VoiceSession.delegate(session, "flow-manager", "billing"))

    assert "already pending" in result
    assert handover.pending is not None


def test_delegate_rejects_an_unknown_target():
    manager = {"flowId": "flow-manager", "agentName": "Billing Manager"}
    session, handover = _delegate_session([manager])

    result = asyncio.run(VoiceSession.delegate(session, "missing", "billing"))

    assert result.startswith("Unknown target_agent_id")
    assert handover.pending is None


def test_delegate_refuses_a_handover_while_a_human_takes_over():
    manager = {"flowId": "flow-manager", "agentName": "Billing Manager"}
    session, handover = _delegate_session([manager])
    session.escalation = SimpleNamespace(
        active=True, is_transferring=True, is_connected=False, is_idle=False
    )

    result = asyncio.run(VoiceSession.delegate(session, "flow-manager", "billing"))

    assert result == "A human handoff is already in progress. Keep helping the caller."
    assert handover.pending is None


def test_delegate_allows_a_handover_when_escalation_is_only_configured():
    manager = {"flowId": "flow-manager", "agentName": "Billing Manager"}
    session, handover = _delegate_session([manager])
    session.escalation = SimpleNamespace(
        active=True, is_transferring=False, is_connected=False, is_idle=True
    )

    result = asyncio.run(VoiceSession.delegate(session, "flow-manager", "billing"))

    assert result.startswith("HANDOVER_CONFIRMATION_REQUIRED")
    assert handover.pending is not None


def test_a_manager_can_ask_to_return_to_the_primary():
    manager = {"flowId": "flow-manager", "agentName": "Billing Manager"}
    session, handover = _delegate_session([manager])
    handover.activate(
        {
            "id": "flow-manager",
            "name": "Billing Manager",
            "versionId": "version-manager",
            "role": "manager",
            "depth": 1,
        }
    )

    result = asyncio.run(VoiceSession.delegate(session, "flow-primary", "done"))

    assert result.startswith("HANDOVER_CONFIRMATION_REQUIRED")
    assert handover.pending is not None
    assert handover.pending.target["id"] == "flow-primary"
    assert handover.pending.target["role"] == "primary"


_MANAGER_IDENTITY = {
    "id": "flow-manager",
    "name": "Billing Manager",
    "versionId": "version-manager",
    "role": "manager",
    "depth": 1,
}
_PRIMARY_IDENTITY = {
    "id": "flow-primary",
    "name": "Support Agent",
    "versionId": "version-primary",
    "role": "primary",
    "depth": 0,
}


def _realtime_gate_session(pending):
    session = object.__new__(VoiceSession)
    session.engine = ENGINE_REALTIME
    session.claims = SimpleNamespace(conversation_id="conversation")
    session.agent_session = SimpleNamespace(
        current_agent=SimpleNamespace(chat_ctx=llm.ChatContext.empty())
    )
    session.escalation = None
    session.consent_gate = None
    session.consent_exchange = False
    session.handover_question_captured = True
    session.handover_switching = False
    session.handover_gate_task = None
    session.handover_reask_task = None
    session.handover_answer_text = None
    session.handover_interim_task = None
    session.handover_speaking = False
    session.opening_pending = False
    session.realtime_turn_id = None
    session.realtime_caller_stopped_at = None
    session.realtime_caller_final_at = None
    session.realtime_first_audio_at = None
    session.realtime_scripted_opening = []
    session.realtime_transcript = None
    session.realtime_usage = None
    session.recording_redaction_active = False
    session.pending_assistant_text = ""
    session.agent_speaking_started_at = None
    session.agent_spoken_at = None
    expired: list[tuple] = []
    reask_events: list[tuple] = []
    failed_events: list[tuple] = []
    resumed: list[bool] = []
    session.events = SimpleNamespace(
        resume_listening=lambda: resumed.append(True),
        handover_expired=lambda *args: expired.append(args),
        handover_reask=lambda *args, **kwargs: reask_events.append((args, kwargs)),
        handover_failed=lambda *args, **kwargs: failed_events.append((args, kwargs)),
    )
    session.handover = SimpleNamespace(
        pending=pending,
        resolve_target=lambda target_id: (
            ({"agentName": "Billing Manager"}, _MANAGER_IDENTITY)
            if target_id == _MANAGER_IDENTITY["id"]
            else None
        ),
    )
    session.prepared = []
    session.scheduled = []
    session.reasks = []
    session.failures = []
    session.expired = expired
    session.reask_events = reask_events
    session.failed_events = failed_events
    session.resumed = resumed

    async def prepare_handover(
        target,
        reason,
        history,
        *,
        settings=None,
        request_id=None,
    ):
        session.prepared.append((settings, reason, history, request_id))
        return SimpleNamespace(engine=ENGINE_REALTIME)

    session.prepare_handover = prepare_handover
    session.schedule_switch = session.scheduled.append
    session.fail_handover = lambda *args, **kwargs: session.failures.append(args)
    session._schedule_handover_reask = session.reasks.append

    async def _speak_failure() -> None:
        session.failures.append("spoken")

    session._speak_handover_failure = _speak_failure
    return session


def test_realtime_yes_switches_only_after_the_answer():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    session = _realtime_gate_session(pending)

    asyncio.run(session._handle_handover_answer("yes"))

    assert session.handover.pending is None
    assert session.handover_switching is True
    [(settings, reason, history, request_id)] = session.prepared
    assert settings == {"agentName": "Billing Manager"}
    assert reason == "billing"
    assert history == []
    assert request_id == pending.request_id
    assert len(session.scheduled) == 1
    assert session.reasks == []


def test_realtime_no_keeps_the_current_agent_and_clears_the_request():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    session = _realtime_gate_session(pending)
    resumed: list[bool] = []
    session.events = SimpleNamespace(resume_listening=lambda: resumed.append(True))

    asyncio.run(session._handle_handover_answer("no thanks"))

    assert session.handover.pending is None
    assert session.scheduled == []
    assert session.reasks == []
    assert resumed == [True]


def test_realtime_an_interim_no_clears_the_request_before_the_final(monkeypatch):
    monkeypatch.setattr(session_runtime, "HANDOVER_INTERIM_GRACE_SECONDS", 0.0)
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    session = _realtime_gate_session(pending)
    resumed: list[bool] = []
    session.events = SimpleNamespace(resume_listening=lambda: resumed.append(True))

    async def run() -> None:
        session._observe_handover_interim("no thanks")
        task = session.handover_interim_task
        assert task is not None
        await task

    asyncio.run(run())

    assert session.handover.pending is None
    assert session.handover_answer_text is None
    assert session.scheduled == []
    assert session.reasks == []
    assert resumed == [True]


def test_realtime_a_partial_no_keeps_the_request_until_the_caller_finishes(
    monkeypatch,
):
    monkeypatch.setattr(session_runtime, "HANDOVER_INTERIM_GRACE_SECONDS", 0.0)
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    session = _realtime_gate_session(pending)

    async def run() -> None:
        session._observe_handover_interim("no")
        session._observe_handover_interim("no, but can you help me")
        task = session.handover_interim_task
        if task is not None:
            await task

    asyncio.run(run())

    assert session.handover.pending is pending
    assert session.scheduled == []
    assert session.reasks == []


def test_realtime_a_decline_reply_is_not_interrupted():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    session = _realtime_gate_session(pending)
    interruptions: list[bool] = []
    session.handover_answer_text = "no thanks"
    session.agent_session.interrupt = lambda **_kwargs: interruptions.append(True)
    session.events = SimpleNamespace(
        resume_listening=lambda: None,
        state=lambda *_args: None,
    )

    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )

    assert interruptions == []


def test_realtime_unscripted_speech_is_still_interrupted_while_unresolved():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    session = _realtime_gate_session(pending)
    interruptions: list[bool] = []
    session.agent_session.interrupt = lambda **_kwargs: interruptions.append(True)
    session.events = SimpleNamespace(
        resume_listening=lambda: None,
        state=lambda *_args: None,
    )

    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )

    assert interruptions == [True]


def test_realtime_unclear_answer_repeats_the_question():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    pending.question = "May I bring in the billing manager?"
    session = _realtime_gate_session(pending)

    asyncio.run(session._handle_handover_answer("what happens then"))

    assert session.handover.pending is pending
    assert pending.attempts == 1
    assert session.reasks == ["May I bring in the billing manager?"]
    assert session.scheduled == []
    assert len(session.reask_events) == 1
    (args, kwargs) = session.reask_events[0]
    assert args[0] == pending.request_id
    assert kwargs["attempt"] == 1


def test_realtime_reasks_stop_at_the_attempt_limit():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    pending.attempts = 2
    session = _realtime_gate_session(pending)

    asyncio.run(session._handle_handover_answer("what happens then"))

    assert session.handover.pending is None
    assert session.reasks == []
    assert session.scheduled == []
    assert len(session.expired) == 1


def test_realtime_an_expired_request_never_switches():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    pending.created_at = "2000-01-01T00:00:00+00:00"
    session = _realtime_gate_session(pending)

    asyncio.run(session._handle_handover_answer("yes"))

    assert session.handover.pending is None
    assert session.scheduled == []
    assert len(session.expired) == 1


def test_realtime_resolve_failure_emits_handover_failed():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    session = _realtime_gate_session(pending)
    session.handover.resolve_target = lambda _target_id: None

    asyncio.run(session._handle_handover_answer("yes"))

    assert session.handover_switching is False
    assert len(session.failed_events) == 1
    (args, kwargs) = session.failed_events[0]
    assert kwargs["code"] == "manager_unavailable"


def test_escalation_connected_blocks_handover_but_idle_does_not():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    session = _realtime_gate_session(pending)
    session.escalation = SimpleNamespace(is_transferring=False, is_connected=True)

    asyncio.run(session._handle_handover_answer("yes"))

    assert session.handover.pending is None
    assert session.scheduled == []
    assert session.resumed == [True]


def test_realtime_captures_the_question_the_caller_is_answering():
    pending = new_pending_handover(
        target=_MANAGER_IDENTITY,
        from_identity=_PRIMARY_IDENTITY,
        reason="billing",
    )
    pending.question = ""
    session = _realtime_gate_session(pending)
    session.handover_question_captured = False
    session.events = SimpleNamespace(assistant_transcript=lambda _text, **_kwargs: None)
    session.realtime_transcript = None
    session.realtime_usage = None
    session.recording_redaction_active = False
    session.pending_assistant_text = ""
    session.agent_speaking_started_at = None
    session.agent_spoken_at = None

    session.on_conversation_item_added(
        SimpleNamespace(
            item=llm.ChatMessage(
                role="assistant",
                content=["Would you like me to connect you with Billing Manager?"],
            )
        )
    )

    assert session.handover_question_captured is True
    assert pending.question == (
        "Would you like me to connect you with Billing Manager?"
    )


def test_prepare_handover_reports_a_manager_build_failure_and_keeps_the_primary(
    monkeypatch,
):
    class _Events:
        def __init__(self) -> None:
            self.started: list[tuple] = []
            self.failed: list[tuple] = []

        def handover_started(self, request_id, from_identity, to_identity, reason):
            self.started.append((request_id, from_identity, to_identity, reason))

        def handover_failed(
            self, request_id, from_identity, to_identity, *, code, message
        ):
            self.failed.append((request_id, from_identity, to_identity, code, message))

    primary = {
        "flowId": "flow-primary",
        "flowVersionId": "version-primary",
        "agentName": "Support Agent",
        "engineMode": ENGINE_REALTIME,
        "realtime": {
            "provider": "openai",
            "model": "gpt-realtime",
            "credentialName": "primary",
        },
        "managerChain": [
            {
                "flowId": "flow-manager",
                "flowVersionId": "version-manager",
                "agentName": "Billing Manager",
                "engineMode": ENGINE_REALTIME,
                "realtime": {
                    "provider": "openai",
                    "model": "gpt-realtime",
                    "credentialName": "missing",
                },
            }
        ],
    }
    claims = SimpleNamespace(username="Caller", email=None, conversation_id="conversation")
    session = object.__new__(VoiceSession)
    session.handover = ManagerHandover(claims, primary)
    session.agent_session = SimpleNamespace(llm=object())
    session.events = _Events()
    session.claims = claims
    session.engine = ENGINE_REALTIME
    session.realtime_transcript = SimpleNamespace(add_tool_call=lambda _call: None)
    session.consent_turn_blocked = lambda: False
    session.delegate = None

    def broken_build(**_kwargs):
        raise RuntimeError("manager credential missing")

    monkeypatch.setattr(session_runtime, "build_realtime_runtime", broken_build)
    monkeypatch.setattr(session_runtime, "build_user", lambda _claims: None)

    plan = asyncio.run(
        VoiceSession.prepare_handover(
            session, session.handover.next_settings, "billing", []
        )
    )

    assert plan is None
    [started] = session.events.started
    assert started[1]["id"] == "flow-primary"
    assert started[2]["id"] == "flow-manager"
    [failed] = session.events.failed
    assert failed[3] == "manager_unavailable"
    assert failed[4] == "The manager agent could not be reached."
    assert session.handover.active_index == 0


def test_apply_handover_reattributes_usage_and_transcript_before_the_manager_speaks():
    order: list[str] = []

    class _Recorder:
        def __init__(self, name: str) -> None:
            self.name = name
            self.settings: list[dict] = []

        def set_agent_settings(self, settings: dict) -> None:
            self.settings.append(settings)
            order.append(f"{self.name}:settings")

        def set_pending_handover(self, _row) -> None:
            order.append(f"{self.name}:divider")

    class _Events:
        def set_engine(self, _engine: str) -> None:
            order.append(f"engine:{_engine}")

        def set_agent(self, _identity) -> None:
            order.append("set_agent")

        def agent_state(self, reason: str) -> None:
            order.append(f"agent_state:{reason}")

        def handover_completed(self, *_args) -> None:
            order.append("completed")

        def skill_call(self, name: str) -> None:
            order.append(f"skill:{name}")

    class _Handover:
        def __init__(self) -> None:
            self.activated: list[dict] = []
            self.pending = object()

        def activate(self, identity: dict) -> None:
            self.activated.append(identity)
            order.append("activate")

    settings = {
        "agentName": "Billing Manager",
        "agentId": "flow-manager",
        "agentVersionId": "version-manager",
        "agentRole": "manager",
        "agentDepth": 1,
        "skills": ["refunds"],
    }
    plan = SimpleNamespace(
        engine=ENGINE_REALTIME,
        realtime=SimpleNamespace(transcript=None, usage=None, knowledge=None),
        request_id="request",
        from_identity={"id": "flow-primary"},
        to_identity={"id": "flow-manager"},
        reason="billing",
        settings=settings,
    )
    transcript = _Recorder("transcript")
    usage = _Recorder("usage")
    session = object.__new__(VoiceSession)
    session.handover = _Handover()
    session.agent_session = SimpleNamespace(on=lambda *_args: None)
    session.events = _Events()
    session.engine = ENGINE_REALTIME
    session.pipeline_bridge = None
    session.knowledge_prefetcher = None
    session.stt_usage = None
    session.tts_warm_up_task = None
    session.realtime_transcript = transcript
    session.realtime_usage = usage
    session.realtime_items_wired = True

    asyncio.run(VoiceSession.apply_handover(session, plan))

    assert session.handover.activated == [{"id": "flow-manager"}]
    assert session.handover.pending is None
    assert transcript.settings == [settings]
    assert usage.settings == [settings]
    assert order.index("transcript:settings") < order.index("usage:settings")
    assert order.index("usage:settings") < order.index("set_agent")
    assert "transcript:divider" in order
    assert "engine:realtime" in order
    assert session.engine == ENGINE_REALTIME


def test_pipeline_to_realtime_keeps_the_frame_divider_only():
    class _Writer:
        def __init__(self) -> None:
            self.settings: list[dict] = []
            self.dividers: list[dict] = []
            self.started = False

        def set_agent_settings(self, settings: dict) -> None:
            self.settings.append(settings)

        def set_pending_handover(self, row: dict) -> None:
            self.dividers.append(row)

        def start(self) -> None:
            self.started = True

    class _Events:
        def set_engine(self, _engine: str) -> None:
            pass

        def set_agent(self, _identity) -> None:
            pass

        def agent_state(self, _reason: str) -> None:
            pass

        def handover_completed(self, *_args) -> None:
            pass

        def skill_call(self, _name: str) -> None:
            pass

    class _Handover:
        def __init__(self) -> None:
            self.pending = object()

        def activate(self, _identity: dict) -> None:
            pass

    writer = _Writer()
    plan = SimpleNamespace(
        engine=ENGINE_REALTIME,
        realtime=SimpleNamespace(transcript=writer, usage=None, knowledge=None),
        request_id="request",
        from_identity={"id": "flow-primary"},
        to_identity={"id": "flow-manager"},
        reason="billing",
        settings={"agentName": "Billing Manager"},
    )
    session = object.__new__(VoiceSession)
    session.handover = _Handover()
    session.agent_session = SimpleNamespace(on=lambda *_args: None)
    session.events = _Events()
    session.engine = ENGINE_PIPELINE
    session.pipeline_bridge = None
    session.knowledge_prefetcher = None
    session.stt_usage = None
    session.tts_warm_up_task = None
    session.realtime_transcript = None
    session.realtime_usage = None
    session.realtime_items_wired = False

    asyncio.run(VoiceSession.apply_handover(session, plan))

    assert writer.started is True
    assert writer.settings == [{"agentName": "Billing Manager"}]
    assert writer.dividers == []


def test_build_realtime_runtime_adds_transfer_tool_only_when_idle(monkeypatch):
    from voice_agent import agent_switch
    from voice_agent.escalation.models import TRANSFER_TOOL_NAME

    from .voice_test_helpers import voice_claims

    async def fake_build(self):
        return []

    monkeypatch.setattr(agent_switch.RealtimeToolBridge, "build", fake_build)
    monkeypatch.setattr(
        agent_switch, "manager_instructions", lambda _settings, _ctx: "instructions"
    )

    async def fake_skill(*_a, **_k):
        return None

    monkeypatch.setattr(agent_switch, "load_realtime_skill_prompt", fake_skill)

    def fake_model(_settings, _user):
        class _FakeModel:
            async def aclose(self) -> None:
                return None

        return _FakeModel()

    monkeypatch.setattr(agent_switch, "build_realtime_model", fake_model)

    claims = voice_claims()
    events = SimpleNamespace()
    user = SimpleNamespace()

    idle = SimpleNamespace(
        settings=SimpleNamespace(active=True, rules=[]),
        is_idle=True,
    )
    runtime = asyncio.run(
        agent_switch.build_realtime_runtime(
            claims=claims,
            agent_settings={},
            events=events,
            user=user,
            context="ctx",
            on_delegate=None,
            escalation=idle,
        )
    )
    names = [getattr(tool, "info", SimpleNamespace(name="")).name
             if hasattr(getattr(tool, "info", None), "name")
             else str(tool)
             for tool in runtime.tools]
    assert any(TRANSFER_TOOL_NAME in name for name in names)
    asyncio.run(agent_switch.close_realtime_runtime(runtime))

    busy = SimpleNamespace(
        settings=SimpleNamespace(active=True, rules=[]),
        is_idle=False,
    )
    runtime_busy = asyncio.run(
        agent_switch.build_realtime_runtime(
            claims=claims,
            agent_settings={},
            events=events,
            user=user,
            context="ctx",
            on_delegate=None,
            escalation=busy,
        )
    )
    assert runtime_busy.tools == []
    asyncio.run(agent_switch.close_realtime_runtime(runtime_busy))

    runtime_none = asyncio.run(
        agent_switch.build_realtime_runtime(
            claims=claims,
            agent_settings={},
            events=events,
            user=user,
            context="ctx",
            on_delegate=None,
            escalation=None,
        )
    )
    assert runtime_none.tools == []
    asyncio.run(agent_switch.close_realtime_runtime(runtime_none))


def test_post_handover_realtime_runtime_keeps_transfer_tool_with_delegate(monkeypatch):
    from voice_agent import agent_switch
    from voice_agent.escalation.models import TRANSFER_TOOL_NAME

    from .voice_test_helpers import voice_claims

    async def fake_build(self):
        return []

    monkeypatch.setattr(agent_switch.RealtimeToolBridge, "build", fake_build)
    monkeypatch.setattr(
        agent_switch, "manager_instructions", lambda _settings, _ctx: "instructions"
    )

    async def fake_skill(*_a, **_k):
        return None

    monkeypatch.setattr(agent_switch, "load_realtime_skill_prompt", fake_skill)

    def fake_model(_settings, _user):
        class _FakeModel:
            async def aclose(self) -> None:
                return None

        return _FakeModel()

    monkeypatch.setattr(agent_switch, "build_realtime_model", fake_model)

    claims = voice_claims()
    events = SimpleNamespace()
    user = SimpleNamespace()

    idle = SimpleNamespace(
        settings=SimpleNamespace(active=True, rules=[]),
        is_idle=True,
    )
    runtime = asyncio.run(
        agent_switch.build_realtime_runtime(
            claims=claims,
            agent_settings={},
            events=events,
            user=user,
            context="ctx",
            on_delegate=lambda _reason: None,
            delegate_candidates=[{"id": "manager-1"}],
            escalation=idle,
        )
    )
    names = [
        getattr(tool, "info", SimpleNamespace(name="")).name
        if hasattr(getattr(tool, "info", None), "name")
        else str(tool)
        for tool in runtime.tools
    ]
    assert any(TRANSFER_TOOL_NAME in name for name in names)
    asyncio.run(agent_switch.close_realtime_runtime(runtime))


def test_prepare_handover_pipeline_bridge_carries_escalation_suppression(monkeypatch):
    from voice_agent.handover import ManagerHandover

    from .voice_test_helpers import voice_claims

    primary = {
        "flowId": "flow-primary",
        "flowVersionId": "version-primary",
        "agentName": "Support Agent",
        "engineMode": "pipeline",
        "managerChain": [
            {
                "flowId": "flow-manager",
                "flowVersionId": "version-manager",
                "agentName": "Billing Manager",
                "engineMode": "pipeline",
            }
        ],
    }
    claims = voice_claims()
    session = object.__new__(VoiceSession)
    session.handover = ManagerHandover(claims, primary)
    session.agent_session = SimpleNamespace(llm=SimpleNamespace())
    session.claims = claims
    session.engine = "pipeline"
    session.vad = SimpleNamespace()
    session.escalation = SimpleNamespace(
        suppresses_reply=True,
        release_reply_suppression=lambda: None,
    )
    session.events = SimpleNamespace(
        handover_started=lambda *_a, **_k: None,
        handover_failed=lambda *_a, **_k: None,
    )

    async def fake_context(**_kwargs):
        return "ctx"

    monkeypatch.setattr(
        session_runtime, "build_handover_context", lambda **_kwargs: "ctx"
    )
    monkeypatch.setattr(session_runtime, "build_user", lambda _claims: None)
    monkeypatch.setattr(
        session_runtime, "build_pipeline_runtime", lambda **kwargs: SimpleNamespace(
            engine=kwargs.get("engine"),
            bridge=kwargs.get("bridge"),
            stt=None,
            tts=None,
            vad=None,
        )
    )

    plan = asyncio.run(
        VoiceSession.prepare_handover(
            session, session.handover.next_settings, "billing", []
        )
    )

    assert plan is not None
    assert plan.engine == "pipeline"
    assert plan.pipeline.bridge._suppress_reply() is True
