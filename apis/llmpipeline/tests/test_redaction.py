"""Policy-driven PII redaction for voice transcripts and webhook payloads.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_redaction.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

from langchain_core.messages import AIMessage, HumanMessage

from app.features.auth.authenticated_user import User
from app.features.langgraph.checkpoint.persistence import save_message, save_transcript
from app.features.langgraph.services.transcript_webhook_service import (
    compose_transcript_payload,
    send_transcript_webhook,
)
from app.features.redaction import (
    RedactionPolicy,
    redact_frames,
    redact_text,
    redaction_audit,
)

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")


def _user() -> User:
    return User(
        user_id=USER_ID,
        username="tester",
        roles=[],
        tenant_id=TENANT_ID,
    )


def test_missing_settings_default_to_every_category():
    policy = RedactionPolicy.from_settings(None)

    assert policy.active is True
    assert policy.categories == ("email", "phone", "credit_card", "ssn", "iban")


def test_tenant_settings_drop_unknown_and_duplicate_categories():
    policy = RedactionPolicy.from_settings(
        {"enabled": True, "categories": ["email", "EMAIL", "nope"]}
    )

    assert policy.categories == ("email",)


def test_empty_category_list_falls_back_to_every_category():
    policy = RedactionPolicy.from_settings({"enabled": True, "categories": []})

    assert policy.categories == ("email", "phone", "credit_card", "ssn", "iban")


def test_disabled_policy_leaves_text_untouched():
    policy = RedactionPolicy.from_settings({"enabled": False})

    assert redact_text("mail me at a@b.com", policy) == ("mail me at a@b.com", {})


def test_email_is_redacted_and_counted():
    text, counts = redact_text(
        "write to jane.doe+tag@example.co.uk please",
        RedactionPolicy.from_settings({"categories": ["email"]}),
    )

    assert text == "write to [REDACTED:email] please"
    assert counts == {"email": 1}


def test_credit_card_requires_a_valid_luhn_number():
    policy = RedactionPolicy.from_settings({"categories": ["credit_card"]})

    redacted, counts = redact_text("card 4111 1111 1111 1111 on file", policy)
    unchanged, no_counts = redact_text("order 4111 1111 1111 1112", policy)

    assert redacted == "card [REDACTED:credit_card] on file"
    assert counts == {"credit_card": 1}
    assert unchanged == "order 4111 1111 1111 1112"
    assert no_counts == {}


def test_ssn_shape_and_invalid_ranges():
    policy = RedactionPolicy.from_settings({"categories": ["ssn"]})

    redacted, counts = redact_text("ssn 123-45-6789", policy)
    unchanged, _ = redact_text("ssn 000-45-6789", policy)

    assert redacted == "ssn [REDACTED:ssn]"
    assert counts == {"ssn": 1}
    assert unchanged == "ssn 000-45-6789"


def test_iban_checksum():
    policy = RedactionPolicy.from_settings({"categories": ["iban"]})

    redacted, counts = redact_text("pay GB82 WEST 1234 5698 7654 32", policy)
    unchanged, _ = redact_text("pay GB82 WEST 1234 5698 7654 33", policy)
    lowercase, lowercase_counts = redact_text("pay gb82 west 1234 5698 7654 32", policy)

    assert "[REDACTED:iban]" in redacted
    assert counts == {"iban": 1}
    assert unchanged == "pay GB82 WEST 1234 5698 7654 33"
    assert "[REDACTED:iban]" in lowercase
    assert lowercase_counts == {"iban": 1}


def test_phone_is_redacted_after_structured_numbers():
    policy = RedactionPolicy.from_settings(
        {"categories": ["credit_card", "phone"]}
    )

    text, counts = redact_text(
        "card 4111 1111 1111 1111, call +1 (415) 555-2671", policy
    )

    assert "4111" not in text
    assert "555-2671" not in text
    assert counts == {"credit_card": 1, "phone": 1}


def test_frames_redact_a_value_split_across_streamed_deltas():
    frames = [
        {"type": "delta", "output": "write to jane@"},
        {"type": "delta", "output": "example.com"},
        {"type": "tool-call", "name": "lookup", "arguments": {"email": "jane@example.com"}},
    ]

    redacted, counts = redact_frames(frames, RedactionPolicy())

    assert [frame.get("output") for frame in redacted[:2]] == ["", "write to [REDACTED:email]"]
    assert redacted[2]["name"] == "lookup"
    assert redacted[2]["arguments"]["email"] == "[REDACTED:email]"
    assert counts == {"email": 2}


def test_redaction_audit_is_ordered_and_totaled():
    audit = redaction_audit({"phone": 2, "email": 1})

    assert audit == {"categories": {"email": 1, "phone": 2}, "total": 3}


def test_compose_payload_redacts_at_delivery_and_merges_stored_audit():
    conversation = SimpleNamespace(
        id=UUID(CONVERSATION_ID),
        flow_version_id=FLOW_VERSION_ID,
    )
    messages = [
        SimpleNamespace(
            role="user",
            content="call me on +1 (415) 555-2671",
            message_metadata=None,
        ),
        SimpleNamespace(
            role="assistant",
            content="[REDACTED:email]",
            message_metadata={"redaction": {"categories": {"email": 1}, "total": 1}},
        ),
    ]

    payload = compose_transcript_payload(
        conversation,
        messages,
        RedactionPolicy.from_settings({"categories": ["email", "phone"]}),
    )

    assert payload["transcript"][0]["content"] == "call me on [REDACTED:phone]"
    assert payload["redaction"] == {
        "redacted": True,
        "categories": {"email": 1, "phone": 1},
        "total": 2,
        "source": "agent",
    }


def test_send_webhook_scopes_the_read_to_the_tenant_and_owner():
    async def run() -> None:
        conversation = SimpleNamespace(
            id=UUID(CONVERSATION_ID),
            flow_version_id=FLOW_VERSION_ID,
        )
        conversation_result = MagicMock()
        conversation_result.scalar_one_or_none.return_value = conversation
        message_result = MagicMock()
        message_result.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute.side_effect = [conversation_result, message_result]

        with patch(
            "app.features.langgraph.services.transcript_webhook_service.deliver_transcript_webhook",
            new=AsyncMock(return_value=True),
        ):
            delivered = await send_transcript_webhook(
                session,
                CONVERSATION_ID,
                "https://example.com/hook",
                _user(),
                {"enabled": True, "categories": ["email"]},
            )

        assert delivered is True
        sql = str(session.execute.call_args_list[0].args[0])

        assert '"run_Conversations"."TenantId"' in sql
        assert '"run_Conversations"."UserId"' in sql

    asyncio.run(run())


def test_send_webhook_returns_false_for_an_unowned_conversation():
    async def run() -> None:
        conversation_result = MagicMock()
        conversation_result.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.execute.return_value = conversation_result
        deliver = AsyncMock(return_value=True)

        with patch(
            "app.features.langgraph.services.transcript_webhook_service.deliver_transcript_webhook",
            new=deliver,
        ):
            delivered = await send_transcript_webhook(
                session,
                CONVERSATION_ID,
                "https://example.com/hook",
                _user(),
                {"enabled": True},
            )

        assert delivered is False
        deliver.assert_not_awaited()

    asyncio.run(run())


def test_save_message_redacts_content_and_records_the_audit():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()

        await save_message(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            message=HumanMessage(content="mail me at jane@example.com"),
            redaction_policy=RedactionPolicy.from_settings(None),
        )

        record = session.add.call_args.args[0]

        assert record.content == "mail me at [REDACTED:email]"
        assert record.message_metadata["redaction"] == {
            "categories": {"email": 1},
            "total": 1,
        }

    asyncio.run(run())


def test_save_transcript_counts_content_and_frame_redactions():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()

        await save_transcript(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            content="mail me at jane@example.com",
            frames=[{"type": "delta", "output": "mail me at jane@example.com"}],
            redaction_policy=RedactionPolicy.from_settings({"categories": ["email"]}),
        )

        record = session.add.call_args.args[0]

        assert record.content == "mail me at [REDACTED:email]"
        assert record.message_metadata["frames"][0]["output"] == "mail me at [REDACTED:email]"
        assert record.message_metadata["redaction"] == {
            "categories": {"email": 2},
            "total": 2,
        }

    asyncio.run(run())


def test_save_transcript_counts_content_and_tool_frame_separately():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()

        await save_transcript(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            content="mail me at jane@example.com",
            frames=[
                {
                    "type": "tool-call",
                    "name": "lookup",
                    "arguments": {"phone": "+1 (415) 555-2671"},
                }
            ],
            redaction_policy=RedactionPolicy.from_settings(None),
        )

        record = session.add.call_args.args[0]

        assert record.message_metadata["redaction"] == {
            "categories": {"email": 1, "phone": 1},
            "total": 2,
        }

    asyncio.run(run())


def test_compose_payload_counts_repeated_categories_across_messages():
    conversation = SimpleNamespace(
        id=UUID(CONVERSATION_ID),
        flow_version_id=FLOW_VERSION_ID,
    )
    messages = [
        SimpleNamespace(
            role="user",
            content="mail me at jane@example.com",
            message_metadata=None,
        ),
        SimpleNamespace(
            role="assistant",
            content="mail [REDACTED:email]",
            message_metadata={"redaction": {"categories": {"email": 1}, "total": 1}},
        ),
    ]

    payload = compose_transcript_payload(
        conversation,
        messages,
        RedactionPolicy.from_settings({"categories": ["email"]}),
    )

    assert payload["redaction"]["categories"] == {"email": 2}
    assert payload["redaction"]["total"] == 2


def test_save_message_redacts_tool_call_metadata():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()
        message = AIMessage(
            content="looking up the contact",
            tool_calls=[
                {
                    "name": "lookup",
                    "args": {"email": "jane@example.com"},
                    "id": "call_1",
                }
            ],
        )

        await save_message(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            message=message,
            redaction_policy=RedactionPolicy.from_settings(None),
        )

        record = session.add.call_args.args[0]

        assert "jane@example.com" not in json.dumps(record.message_metadata)
        assert record.message_metadata["redaction"]["categories"] == {"email": 1}
        assert record.message_metadata["tool_calls"][0]["id"] == "call_1"

    asyncio.run(run())


def test_bare_short_digit_runs_are_not_phones():
    policy = RedactionPolicy.from_settings({"categories": ["phone"]})

    unchanged, no_counts = redact_text("reference 20240101", policy)
    redacted, counts = redact_text("call 4155552671", policy)

    assert unchanged == "reference 20240101"
    assert no_counts == {}
    assert redacted == "call [REDACTED:phone]"
    assert counts == {"phone": 1}
