"""Voice call timing and terminal-status persistence tests for #373 (S10).

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_persistence.py -q
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from langchain_core.messages import AIMessage
from livekit.agents import metrics

from voice_agent import persistence
from voice_agent.metadata import VoiceJobClaims
from voice_agent.persistence import (
    VoiceConversationLifecycle,
    VoiceTurnTimingRecorder,
    persist_voice_introduction,
)
from voice_agent.usage import RealtimeCallTokens

FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")

TIMING = {
    "stt_ms": 90,
    "llm_first_token_ms": 120,
    "tts_first_audio_ms": 300,
    "turn_total_ms": 700,
}


def _claims(*, mode: str = "live") -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id=str(uuid4()),
        mode=mode,
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
        username="voice-tester",
        email="voice-tester@example.com",
    )


class _FakeSession:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class _FakeSessionContext:
    def __init__(self, session: _FakeSession) -> None:
        self._session = session
        self.entered = False

    async def __aenter__(self) -> _FakeSession:
        self.entered = True
        return self._session

    async def __aexit__(self, *_args) -> None:
        return None


def _patch_session(monkeypatch) -> tuple[_FakeSession, _FakeSessionContext]:
    session = _FakeSession()
    context = _FakeSessionContext(session)
    monkeypatch.setattr(
        persistence,
        "get_db_session_context",
        lambda _name: context,
    )
    return session, context


def test_introduction_is_saved_as_an_assistant_message(monkeypatch):
    session, _context = _patch_session(monkeypatch)
    save = AsyncMock()
    monkeypatch.setattr(persistence.conversation_service, "save_message", save)
    claims = _claims()

    async def run() -> None:
        await persist_voice_introduction(claims, {}, "  Hi there.  ")
        await persist_voice_introduction(claims, {}, "   ")

    asyncio.run(run())

    save.assert_awaited_once()
    kwargs = save.await_args.kwargs
    assert kwargs["conversation_id"] == claims.conversation_id
    assert isinstance(kwargs["message"], AIMessage)
    assert kwargs["message"].content == "Hi there."
    assert session.commits == 1


def test_introduction_request_keeps_the_voice_channel_for_both_engines():
    claims = _claims()
    pipeline = persistence._voice_message_request(
        claims, {"llm": {"provider": "openai", "model": "gpt-4o"}}
    )
    realtime = persistence._voice_message_request(
        claims, {"realtime": {"provider": "googlegemini", "model": "gemini-live"}}
    )

    assert pipeline.channel == realtime.channel == "voice"
    assert pipeline.flow_version_id == realtime.flow_version_id == str(
        claims.flow_version_id
    )


def test_test_mode_writes_turn_timing(monkeypatch):
    session, _context = _patch_session(monkeypatch)
    save = AsyncMock()
    monkeypatch.setattr(persistence.conversation_service, "save_voice_turn_timing", save)
    claims = _claims(mode="test")

    asyncio.run(VoiceTurnTimingRecorder(claims)(1, TIMING))

    save.assert_awaited_once_with(
        db_session=session,
        conversation_id=claims.conversation_id,
        timing=TIMING,
    )
    assert session.commits == 1


def test_lifecycle_closes_the_conversation_row_created_by_the_api(monkeypatch):
    session, _context = _patch_session(monkeypatch)
    finish = AsyncMock()
    monkeypatch.setattr(
        persistence.conversation_service, "finish_voice_conversation", finish
    )
    claims = _claims(mode="test")

    asyncio.run(VoiceConversationLifecycle(claims).finish(failed=False))

    finish.assert_awaited_once_with(
        db_session=session,
        conversation_id=claims.conversation_id,
        failed=False,
        user_id=USER_ID,
    )
    assert session.commits == 1


def test_lifecycle_touches_the_conversation_until_it_finishes(monkeypatch):
    session, _context = _patch_session(monkeypatch)
    touch = AsyncMock()
    monkeypatch.setattr(
        persistence.conversation_service, "touch_voice_conversation", touch
    )
    finish = AsyncMock()
    monkeypatch.setattr(
        persistence.conversation_service, "finish_voice_conversation", finish
    )
    claims = _claims()
    lifecycle = VoiceConversationLifecycle(claims)

    async def run() -> None:
        await lifecycle.touch()
        await lifecycle.finish(failed=False)
        await lifecycle.touch()

    asyncio.run(run())

    touch.assert_awaited_once_with(
        db_session=session,
        conversation_id=claims.conversation_id,
        user_id=USER_ID,
    )
    assert session.commits == 2


def test_a_failed_heartbeat_does_not_end_the_call(monkeypatch):
    _patch_session(monkeypatch)
    touch = AsyncMock(side_effect=RuntimeError("database is down"))
    monkeypatch.setattr(
        persistence.conversation_service, "touch_voice_conversation", touch
    )
    lifecycle = VoiceConversationLifecycle(_claims())

    asyncio.run(lifecycle.touch())

    touch.assert_awaited_once()


def test_turn_timing_is_saved_through_the_conversation_service(monkeypatch):
    session, _context = _patch_session(monkeypatch)
    save = AsyncMock()
    monkeypatch.setattr(persistence.conversation_service, "save_voice_turn_timing", save)
    claims = _claims()

    asyncio.run(VoiceTurnTimingRecorder(claims)(7, TIMING))

    save.assert_awaited_once_with(
        db_session=session,
        conversation_id=claims.conversation_id,
        timing=TIMING,
    )
    assert session.commits == 1


def test_lifecycle_writes_the_terminal_status_only_once(monkeypatch):
    session, _context = _patch_session(monkeypatch)
    finish = AsyncMock()
    monkeypatch.setattr(
        persistence.conversation_service, "finish_voice_conversation", finish
    )
    claims = _claims()
    lifecycle = VoiceConversationLifecycle(claims)

    async def run() -> None:
        await lifecycle.finish(failed=True)
        await lifecycle.finish(failed=False)

    asyncio.run(run())

    finish.assert_awaited_once_with(
        db_session=session,
        conversation_id=claims.conversation_id,
        failed=True,
        user_id=USER_ID,
    )
    assert session.commits == 1


def test_call_end_is_saved_and_a_failure_never_reaches_teardown(monkeypatch):
    session, _context = _patch_session(monkeypatch)
    save = AsyncMock()
    monkeypatch.setattr(persistence.conversation_service, "save_voice_call_end", save)
    claims = _claims()
    lifecycle = VoiceConversationLifecycle(claims)

    async def run() -> None:
        await lifecycle.record_end(reason="agent_ended_call")
        await lifecycle.record_end(usage={"inputTokens": 1})
        await lifecycle.record_end(usage=None)
        save.side_effect = RuntimeError("database is down")
        await lifecycle.record_end(reason="error")

    asyncio.run(run())

    first, second, _failed = (call.kwargs["end"] for call in save.await_args_list)
    assert first["reason"] == "agent_ended_call"
    assert first["endedAt"]
    assert second == {"usage": {"inputTokens": 1}}
    assert session.commits == 2


def test_a_stuck_call_end_write_is_abandoned(monkeypatch):
    _patch_session(monkeypatch)
    monkeypatch.setattr(persistence, "RECORD_END_TIMEOUT_SECONDS", 0.01)

    async def hang(**_kwargs) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(persistence.conversation_service, "save_voice_call_end", hang)
    asyncio.run(VoiceConversationLifecycle(_claims()).record_end(reason="error"))


def test_realtime_tokens_total_across_replies_and_flag_a_silent_one():
    def reply(input_tokens: int, output_tokens: int) -> metrics.RealtimeModelMetrics:
        return metrics.RealtimeModelMetrics(
            request_id="response",
            timestamp=1.0,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            input_token_details=metrics.RealtimeModelMetrics.InputTokenDetails(),
            output_token_details=metrics.RealtimeModelMetrics.OutputTokenDetails(),
        )

    tokens = RealtimeCallTokens()
    assert tokens.as_usage() is None
    tokens.add(reply(100, 20), "gpt-realtime")
    tokens.add(reply(50, 10), "gpt-realtime")
    assert tokens.as_usage() == {
        "inputTokens": 150,
        "outputTokens": 30,
        "isPartial": False,
        "models": ["gpt-realtime"],
    }
    tokens.add(reply(0, 0))
    assert tokens.as_usage()["isPartial"] is True
