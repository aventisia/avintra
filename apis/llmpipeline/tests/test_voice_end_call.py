"""The agent ends a voice call once the conversation is over."""

from __future__ import annotations

import asyncio
import functools
from types import SimpleNamespace

import pytest

from app.features.langgraph.services import tool_approval
from app.features.langgraph.services.tool_approval import request_tool_approvals
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_loader import load_platform_tools
from voice_agent import session_runtime
from voice_agent.events import VoiceSessionEvents
from voice_agent.session_runtime import VoiceSession


def _async_test(test):
    @functools.wraps(test)
    def run():
        asyncio.run(test())

    return run


def _session() -> VoiceSession:
    events = VoiceSessionEvents("conversation-1")
    session = VoiceSession(
        ctx=None,
        claims=SimpleNamespace(conversation_id="conversation-1"),
        agent_settings={},
        started_at=0.0,
        events=events,
        lifecycle=None,
        caller_identity="user-1",
    )
    events.on_end_call = session.request_end_call
    return session


def _agent_state(session: VoiceSession, state: str) -> None:
    session.on_agent_state_changed(SimpleNamespace(new_state=state, old_state="idle"))


def _caller_state(session: VoiceSession, state: str) -> None:
    session.on_user_state_changed(
        SimpleNamespace(new_state=state, old_state="listening", created_at=None)
    )


def _end_call_result(status: str = "success") -> dict:
    return {"tool_call_id": "call-1", "name": "end_call", "args": {}, "status": status}


@pytest.fixture(autouse=True)
def _fast_end_call(monkeypatch):
    monkeypatch.setattr(session_runtime, "END_CALL_TAIL_SECONDS", 0.01)
    monkeypatch.setattr(session_runtime, "END_CALL_MAX_WAIT_SECONDS", 0.2)


def test_end_call_is_a_registered_platform_tool():
    registry = ToolRegistry()
    load_platform_tools(registry)

    assert registry.get("end_call") is not None


def test_a_failed_end_call_does_not_end_the_call():
    session = _session()

    session.events.tool_call(_end_call_result(status="error"))

    assert session.end_call_requested is False


def test_other_tools_do_not_end_the_call():
    session = _session()

    session.events.tool_call({**_end_call_result(), "name": "lookup"})

    assert session.end_call_requested is False


@_async_test
async def test_the_call_ends_after_the_goodbye_finishes_playing():
    session = _session()
    _agent_state(session, "thinking")

    session.events.tool_call(_end_call_result())
    _agent_state(session, "speaking")
    await asyncio.sleep(0.05)
    assert session.disconnected.is_set() is False

    _agent_state(session, "listening")
    await asyncio.sleep(0.05)

    assert session.close_reason == "agent_ended_call"
    assert session.disconnected.is_set()


@_async_test
async def test_a_goodbye_already_playing_when_the_tool_finishes_still_ends_the_call():
    session = _session()
    _agent_state(session, "speaking")

    session.events.tool_call(_end_call_result())
    _agent_state(session, "listening")
    await asyncio.sleep(0.05)

    assert session.close_reason == "agent_ended_call"


@_async_test
async def test_a_caller_talking_over_the_goodbye_keeps_the_call_open():
    session = _session()
    _agent_state(session, "thinking")
    session.events.tool_call(_end_call_result())
    _agent_state(session, "speaking")

    _caller_state(session, "speaking")
    _agent_state(session, "listening")
    await asyncio.sleep(0.3)

    assert session.close_reason == ""
    assert session.end_call_requested is False


@_async_test
async def test_a_call_that_never_speaks_after_end_call_still_ends():
    session = _session()
    _agent_state(session, "thinking")

    session.events.tool_call(_end_call_result())
    await asyncio.sleep(0.4)

    assert session.close_reason == "agent_ended_call"


@_async_test
async def test_a_second_end_call_after_the_caller_resumed_ends_the_call():
    session = _session()
    session.events.tool_call(_end_call_result())
    _caller_state(session, "speaking")
    _agent_state(session, "thinking")

    session.events.tool_call(_end_call_result())
    _agent_state(session, "speaking")
    _agent_state(session, "listening")
    await asyncio.sleep(0.05)

    assert session.close_reason == "agent_ended_call"


def test_a_voice_request_runs_end_call_without_an_approval_pause():
    request = SimpleNamespace(is_voice_agent=True, tool_config=[])

    assert request_tool_approvals([{"id": "call-1", "name": "end_call", "args": {}}], request) == {}


def test_a_non_voice_request_never_skips_approval_for_a_tool_named_end_call(monkeypatch):
    request = SimpleNamespace(is_voice_agent=False, tool_config=[])
    paused: list = []
    monkeypatch.setattr(
        tool_approval,
        "interrupt",
        lambda pending: paused.extend(pending) or {},
    )

    request_tool_approvals([{"id": "call-1", "name": "end_call", "args": {}}], request)

    assert [item["name"] for item in paused] == ["end_call"]
