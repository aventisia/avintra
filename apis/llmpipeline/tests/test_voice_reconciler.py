"""Stale voice-session reconciler tests.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_reconciler.py -q
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.voice_sessions import reconciler


LAST_SEEN = datetime(2026, 12, 9, 10, 2, tzinfo=timezone.utc)


class _FakeResult:
    def __init__(self, ids) -> None:
        self._ids = list(ids)

    def all(self):
        return [SimpleNamespace(id=item, last_modified_on=LAST_SEEN) for item in self._ids]


class _FakeSession:
    def __init__(
        self,
        *,
        ids=(),
        closed=(),
        error: Exception | None = None,
    ) -> None:
        self.ids = list(ids)
        self.closed = list(closed)
        self.error = error
        self.statements = []
        self.commits = 0

    async def execute(self, statement):
        if self.error is not None:
            raise self.error
        self.statements.append(statement)
        if getattr(statement, "is_select", False):
            return _FakeResult(self.ids)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: self.closed))

    async def commit(self) -> None:
        self.commits += 1


class _FakeSessionContext:
    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeSession:
        return self._session

    async def __aexit__(self, *_exc) -> bool:
        return False


def _patch_session(monkeypatch, session: _FakeSession) -> None:
    monkeypatch.setattr(
        reconciler,
        "get_db_session_context",
        lambda _name: _FakeSessionContext(session),
    )


def test_stale_voice_sweep_redacts_before_failing_expired_conversations(monkeypatch):
    ids = [uuid4(), uuid4(), uuid4()]
    session = _FakeSession(ids=ids, closed=ids[:2])
    _patch_session(monkeypatch, session)
    redact = AsyncMock(return_value=3)
    monkeypatch.setattr(reconciler, "redact_pending_transcript_rows", redact)
    attach = AsyncMock(return_value=True)
    monkeypatch.setattr(reconciler, "attach_voice_call_end", attach)

    count = asyncio.run(reconciler.close_stale_voice_conversations())

    assert count == 2
    redact.assert_awaited_once_with(conversation_ids=ids)
    assert session.commits == 2
    assert [call.args[1] for call in attach.await_args_list] == [str(i) for i in ids[:2]]
    assert attach.await_args.args[2] == {
        "reason": "connection_lost",
        "endedAt": LAST_SEEN.isoformat(),
    }
    select_statement, update_statement = session.statements
    assert getattr(select_statement, "is_select", False)
    sql = str(
        update_statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )
    assert 'UPDATE "run_Conversations"' in sql
    assert "lower(\"run_Conversations\".\"Channel\") = 'voice'" in sql
    assert "lower(\"run_Conversations\".\"Status\") = 'active'" in sql
    assert "'Failed'" in sql
    assert "LastModifiedOn" in sql


def test_stale_voice_sweep_logs_and_swallows_a_database_error(monkeypatch):
    session = _FakeSession(error=RuntimeError("database is down"))
    _patch_session(monkeypatch, session)
    errors: list[str] = []
    monkeypatch.setattr(
        reconciler.logger,
        "exception",
        lambda message, *_args, **_kwargs: errors.append(message),
    )

    assert asyncio.run(reconciler.close_stale_voice_conversations()) == 0
    assert errors == ["[voice-reconciler] stale conversation sweep failed"]


def test_reconciler_redacts_leftovers_before_the_first_sweep(monkeypatch):
    calls: list[str] = []

    async def recover() -> int:
        calls.append("recover")
        return 0

    async def sweep() -> int:
        calls.append("sweep")
        return 0

    monkeypatch.setattr(reconciler, "redact_leftover_voice_transcripts", recover)
    monkeypatch.setattr(reconciler, "close_stale_voice_conversations", sweep)
    monkeypatch.setattr(reconciler, "VOICE_RECONCILE_INTERVAL_SECONDS", 0.01)

    async def run() -> None:
        handle = reconciler.start_reconciler()
        await asyncio.sleep(0.1)
        await reconciler.stop_reconciler(handle)

    asyncio.run(run())

    assert calls[0] == "recover"
    assert "sweep" in calls


def test_reconciler_sweeps_on_an_interval_and_stops(monkeypatch):
    sweeps: list[int] = []

    async def recover() -> int:
        return 0

    async def sweep() -> int:
        sweeps.append(1)
        return 0

    monkeypatch.setattr(reconciler, "redact_leftover_voice_transcripts", recover)
    monkeypatch.setattr(reconciler, "close_stale_voice_conversations", sweep)
    monkeypatch.setattr(reconciler, "VOICE_RECONCILE_INTERVAL_SECONDS", 0.01)

    async def run() -> None:
        handle = reconciler.start_reconciler()
        await asyncio.sleep(0.1)
        await reconciler.stop_reconciler(handle)
        stopped_at = len(sweeps)
        await asyncio.sleep(0.02)
        assert len(sweeps) == stopped_at
        assert handle.task is not None
        assert handle.task.done()

    asyncio.run(run())

    assert len(sweeps) >= 2
