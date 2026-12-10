"""Crash recovery for transcript rows a voice worker left pending.

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_voice_transcript_recovery.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

from app.features.redaction.ai_detector import AiRedaction
from app.features.voice_sessions import transcript_recovery

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
CONVERSATION_ID = UUID("55555555-5555-5555-5555-555555555555")
MESSAGE_ID = UUID("66666666-6666-6666-6666-666666666666")
POLICY = {
    "categories": [{"name": "Email"}],
    "ai": {"provider": "openai", "model": "gpt-4o-mini"},
}


class _Result:
    def __init__(self, rows) -> None:
        self._rows = list(rows)

    def all(self):
        return list(self._rows)


class _FakeSession:
    def __init__(self, rows) -> None:
        self.rows = list(rows)
        self.updates = []
        self.commits = 0

    async def execute(self, statement, params=None):
        if params is None:
            return _Result(self.rows)
        self.updates.append(params)
        if "content" not in params:
            for message, _conversation in self.rows:
                if message.id == params["id"]:
                    block = dict(message.message_metadata.get("redaction") or {})
                    block.update(json.loads(params["patch"]))
                    message.message_metadata["redaction"] = block
        return SimpleNamespace(rowcount=1)

    async def commit(self) -> None:
        self.commits += 1


class _FakeContext:
    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeSession:
        return self._session

    async def __aexit__(self, *_args) -> bool:
        return False


class _StubDetector:
    calls = []
    users = []

    def __init__(self, _ai, user, **_kwargs) -> None:
        self.users.append(user)

    async def redact(self, records):
        self.calls.append(list(records))
        return [
            AiRedaction(
                record.replace("jane@example.com", "[REDACTED:Email]"),
                {"Email": 1},
                (("Email", "jane@example.com"),),
            )
            for record in records
        ]


def _conversation(*, status: str = "completed") -> SimpleNamespace:
    return SimpleNamespace(
        id=CONVERSATION_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        space_id=None,
        status=status,
        flow_version_id=FLOW_VERSION_ID,
    )


def _message(metadata: dict) -> SimpleNamespace:
    return SimpleNamespace(
        id=MESSAGE_ID,
        conversation_id=CONVERSATION_ID,
        content="mail jane@example.com",
        message_metadata=metadata,
    )


def _pending_metadata() -> dict:
    return {
        "redaction": {
            "status": "pending",
            "policy": POLICY,
            "envType": "dev",
        }
    }


def _install(monkeypatch, session: _FakeSession) -> None:
    _StubDetector.calls = []
    _StubDetector.users = []
    monkeypatch.setattr(
        transcript_recovery,
        "get_db_session_context",
        lambda _name: _FakeContext(session),
    )
    monkeypatch.setattr(transcript_recovery, "AiPiiDetector", _StubDetector)


def test_recovery_redacts_a_pending_row_and_marks_it_redacted(monkeypatch):
    session = _FakeSession([(_message(_pending_metadata()), _conversation())])
    _install(monkeypatch, session)

    count = asyncio.run(
        transcript_recovery.redact_pending_transcript_rows(
            conversation_ids=[CONVERSATION_ID]
        )
    )

    assert count == 1
    assert len(_StubDetector.calls) == 1
    [update] = session.updates
    assert update["content"] == "mail [REDACTED:Email]"
    assert json.loads(update["patch"])["redaction"] == {
        "status": "redacted",
        "categories": {"Email": 1},
        "total": 1,
    }
    assert session.commits == 1


def test_recovery_mints_a_worker_token_while_the_call_is_still_active(monkeypatch):
    session = _FakeSession(
        [(_message(_pending_metadata()), _conversation(status="active"))]
    )
    _install(monkeypatch, session)
    tokens = []

    def issue(user, *, conversation_id):
        tokens.append(conversation_id)
        return "recovery-token"

    monkeypatch.setattr(transcript_recovery, "issue_recovery_token", issue)

    asyncio.run(
        transcript_recovery.redact_pending_transcript_rows(
            conversation_ids=[CONVERSATION_ID]
        )
    )

    assert tokens == [CONVERSATION_ID]
    assert _StubDetector.users[0].access_token == "recovery-token"


def test_recovery_fails_closed_when_the_policy_snapshot_is_missing(monkeypatch):
    session = _FakeSession(
        [(_message({"redaction": {"status": "pending"}}), _conversation())]
    )
    _install(monkeypatch, session)

    count = asyncio.run(
        transcript_recovery.redact_pending_transcript_rows(
            conversation_ids=[CONVERSATION_ID]
        )
    )

    assert count == 0
    assert _StubDetector.calls == []
    [update] = session.updates
    assert "content" not in update
    assert json.loads(update["patch"])["status"] == "failed"
    message = session.rows[0][0]
    assert message.message_metadata["redaction"]["status"] == "failed"


def test_recovery_requires_a_scope():
    try:
        asyncio.run(transcript_recovery.redact_pending_transcript_rows())
    except ValueError as error:
        assert "conversation ids" in str(error)
    else:  # pragma: no cover - the guard must reject an unscoped sweep
        raise AssertionError("an unscoped recovery sweep must fail")


def test_recovery_scopes_the_query_to_the_stale_conversations():
    seen = []

    class _RecordingSession(_FakeSession):
        async def execute(self, statement, params=None):
            if params is None:
                seen.append(str(statement))
            return await super().execute(statement, params)

    session = _RecordingSession([])

    async def run():
        from app.features.voice_sessions import transcript_recovery as module

        original = module.get_db_session_context
        module.get_db_session_context = lambda _name: _FakeContext(session)
        try:
            await module.redact_pending_transcript_rows(
                conversation_ids=[CONVERSATION_ID]
            )
        finally:
            module.get_db_session_context = original

    asyncio.run(run())

    assert len(seen) == 1
    assert "run_ConversationMessages" in seen[0]
    assert "run_Conversations" in seen[0]
