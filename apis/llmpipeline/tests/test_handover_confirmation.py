"""Shared handover-confirmation contract tests.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_handover_confirmation.py -q
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

from app.features.langgraph.services.conversation_service import ConversationService
from app.features.langgraph.services.handover_confirmation import (
    ANSWER_NO,
    ANSWER_UNCLEAR,
    ANSWER_YES,
    PendingHandover,
    classify_handover_answer,
    handover_entry_for,
    new_pending_handover,
    resolve_handover_target,
    text_handover_candidates,
)

from app.features.langgraph.tools.voice_handover_tool import request_handover_candidates
from app.features.llm_providers.llm_providers_schemas import LLMRequest

PRIMARY = {
    "id": "flow-primary",
    "name": "Support Agent",
    "versionId": "version-primary",
    "role": "primary",
    "depth": 0,
}
MANAGER_ONE = {
    "id": "flow-manager",
    "name": "Billing Manager",
    "versionId": "version-manager",
    "role": "manager",
    "depth": 1,
}
MANAGER_TWO = {
    "id": "flow-retention",
    "name": "Retention Manager",
    "versionId": "version-retention",
    "role": "manager",
    "depth": 2,
}


def _entry(agent: dict, prompt: str = "prompt") -> dict:
    return {"agent": agent, "request": {"voice_system_prompt": prompt}}


def test_affirmative_answers_are_yes():
    for text in (
        "yes",
        "Yeah!",
        "yes please",
        "go ahead",
        "sounds good",
        "iya",
        "boleh",
        "silakan",
    ):
        assert classify_handover_answer(text) == ANSWER_YES, text


def test_refusals_are_no():
    for text in (
        "no",
        "No thanks.",
        "not okay",
        "don't",
        "tidak",
        "nggak mau",
        "batal",
    ):
        assert classify_handover_answer(text) == ANSWER_NO, text


def test_anything_else_is_unclear():
    for text in (
        "",
        "what?",
        "maybe later",
        "yes but what will it cost",
        "I need a refund please",
        "yes, but why",
        "yes no thanks",
    ):
        assert classify_handover_answer(text) == ANSWER_UNCLEAR, text


def test_a_leading_affirmative_survives_extra_words():
    for text in (
        "yes please transfer me to billing now",
        "yes I need help with my invoice",
        "yeah go ahead and connect me please",
    ):
        assert classify_handover_answer(text) == ANSWER_YES, text


def test_a_created_at_that_cannot_be_read_is_expired():
    pending = PendingHandover(
        request_id="request",
        target=MANAGER_ONE,
        from_identity=PRIMARY,
        reason="billing",
        created_at="",
    )

    assert pending.expired() is True


def test_pending_metadata_round_trips():
    pending = new_pending_handover(
        target=MANAGER_ONE,
        from_identity=PRIMARY,
        reason="billing",
        entry={"voice_system_prompt": "manager"},
        tail=[_entry(MANAGER_TWO)],
    )
    pending.question = "May I connect you?"
    pending.attempts = 1

    restored = PendingHandover.from_metadata(pending.to_metadata())

    assert restored is not None
    assert restored.request_id == pending.request_id
    assert restored.target == MANAGER_ONE
    assert restored.from_identity == PRIMARY
    assert restored.reason == "billing"
    assert restored.question == "May I connect you?"
    assert restored.entry == {"voice_system_prompt": "manager"}
    assert restored.tail == [_entry(MANAGER_TWO)]
    assert restored.attempts == 1


def test_pending_expires_after_the_ttl():
    pending = new_pending_handover(
        target=MANAGER_ONE,
        from_identity=PRIMARY,
        reason="billing",
    )
    pending.created_at = (
        datetime.now(timezone.utc) - timedelta(minutes=16)
    ).isoformat()

    assert pending.expired() is True


def _chain_for_manager() -> list[dict]:
    return [
        _entry(MANAGER_ONE),
        _entry(MANAGER_TWO),
        {
            "agent": PRIMARY,
            "request": {"voice_system_prompt": "primary"},
        },
    ]


def test_a_manager_can_select_any_other_manager_or_the_primary():
    candidates = text_handover_candidates(
        [_entry(MANAGER_ONE), {"agent": PRIMARY, "request": {}}]
    )

    assert candidates == [MANAGER_ONE, PRIMARY]


def test_the_primary_target_keeps_every_manager_in_its_tail():
    found = handover_entry_for(_chain_for_manager(), PRIMARY["id"])

    assert found is not None
    agent, request, tail = found
    assert agent == PRIMARY
    assert request is not None
    assert tail == [_entry(MANAGER_ONE), _entry(MANAGER_TWO)]


def test_a_manager_target_keeps_every_other_agent_in_its_tail():
    found = handover_entry_for(_chain_for_manager(), MANAGER_TWO["id"])

    assert found is not None
    _agent, _request, tail = found
    assert tail == [
        _entry(MANAGER_ONE),
        {"agent": PRIMARY, "request": {"voice_system_prompt": "primary"}},
    ]


def test_resolve_handover_target_accepts_the_default_only_when_single():
    assert resolve_handover_target([MANAGER_ONE, PRIMARY], "") is None
    assert resolve_handover_target([MANAGER_ONE], "") == MANAGER_ONE
    assert resolve_handover_target([MANAGER_ONE, PRIMARY], PRIMARY["id"]) == PRIMARY
    assert resolve_handover_target([MANAGER_ONE, PRIMARY], "missing") is None


def test_configured_handover_targets_win_over_the_text_chain():
    request = LLMRequest(
        provider="openai",
        model="gpt-4o",
        input="hi",
        is_voice_agent=True,
        manager_chain=[_entry(MANAGER_ONE)],
        handover_targets=[MANAGER_TWO],
    )

    assert request_handover_candidates(request) == [MANAGER_TWO]


class _Rows:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _Session:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    async def execute(self, _query):
        return _Rows(self._rows)


def _row(metadata: dict) -> SimpleNamespace:
    return SimpleNamespace(message_metadata=metadata)


def _load(rows: list):
    return asyncio.run(
        ConversationService().load_pending_handover(_Session(rows), str(uuid4()))
    )


def test_a_terminal_answer_retires_the_pending_request():
    pending = new_pending_handover(
        target=MANAGER_ONE,
        from_identity=PRIMARY,
        reason="billing",
    )
    rows = [
        _row(
            {
                "handover_confirmation": {
                    "requestId": pending.request_id,
                    "answer": "declined",
                }
            }
        ),
        _row({"pending_handover": pending.to_metadata()}),
    ]

    assert _load(rows) is None


def test_the_latest_question_restores_the_pending_request():
    pending = new_pending_handover(
        target=MANAGER_ONE,
        from_identity=PRIMARY,
        reason="billing",
    )
    pending.question = "May I connect you?"

    restored = _load([_row({"pending_handover": pending.to_metadata()})])

    assert restored is not None
    assert restored.request_id == pending.request_id
    assert restored.question == "May I connect you?"


def test_reasks_raise_the_restored_attempt_count():
    pending = new_pending_handover(
        target=MANAGER_ONE,
        from_identity=PRIMARY,
        reason="billing",
    )
    rows = [
        _row({"pending_handover": pending.to_metadata()}),
        _row(
            {
                "handover_confirmation": {
                    "requestId": pending.request_id,
                    "answer": "reask",
                }
            }
        ),
    ]

    restored = _load(rows)

    assert restored is not None
    assert restored.attempts == 1
