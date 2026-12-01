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
    redaction_spans,
)

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")

EMAIL_PATTERN = r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w-])"
PHONE_PATTERN = (
    r"(?<![\w+-])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})"
    r"[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?![\w-])"
)

EMAIL_RULE = {"name": "Email", "terms": [], "pattern": EMAIL_PATTERN, "enabled": True}
PHONE_RULE = {"name": "Phone", "terms": [], "pattern": PHONE_PATTERN, "enabled": True}
EMPLOYEE_RULE = {
    "name": "Employee ID",
    "terms": ["EMP-1042", "EMP-9"],
    "pattern": None,
    "enabled": True,
}


def _user() -> User:
    return User(
        user_id=USER_ID,
        username="tester",
        roles=[],
        tenant_id=TENANT_ID,
    )


def test_missing_settings_protect_nothing():
    policy = RedactionPolicy.from_settings(None)

    assert policy.active is False
    assert policy.recording_active is False
    assert policy.rules == ()


def test_empty_categories_protect_nothing():
    policy = RedactionPolicy.from_settings({"enabled": True, "categories": []})

    assert policy.active is False
    assert policy.rules == ()


def test_configured_rules_are_trimmed_deduplicated_and_bounded():
    policy = RedactionPolicy.from_settings(
        {
            "categories": [
                {"name": "  Email  ", "terms": [], "pattern": EMAIL_PATTERN},
                {"name": "email", "terms": ["ignored"], "pattern": None},
                {"name": "No matchers", "terms": [], "pattern": None},
                {"name": "Broken", "terms": [], "pattern": "(", "enabled": True},
                {"name": "Paused", "terms": ["secret"], "pattern": None, "enabled": False},
            ]
        }
    )

    assert [rule.name for rule in policy.rules] == ["Email"]
    assert policy.active is True


def test_known_name_category_uses_builtin_pattern():
    policy = RedactionPolicy.from_settings({"categories": ["email", "unknown_badge"]})

    assert [rule.name for rule in policy.rules] == ["email"]
    redacted, counts = redact_text("mail jane@example.com", policy)
    assert redacted == "mail [REDACTED:email]"
    assert counts == {"email": 1}


def test_child_switches_disable_their_own_path():
    transcript_off = RedactionPolicy.from_settings(
        {"transcriptEnabled": False, "categories": [EMAIL_RULE]}
    )
    recording_off = RedactionPolicy.from_settings(
        {"recordingEnabled": False, "categories": [EMAIL_RULE]}
    )

    assert transcript_off.active is False
    assert transcript_off.recording_active is True
    assert recording_off.active is True
    assert recording_off.recording_active is False


def test_disabled_transcript_switch_leaves_text_untouched():
    policy = RedactionPolicy.from_settings(
        {"transcriptEnabled": False, "categories": [EMAIL_RULE]}
    )

    assert redact_text("mail me at a@b.com", policy) == ("mail me at a@b.com", {})


def test_redaction_spans_point_at_only_the_matched_values():
    policy = RedactionPolicy.from_settings({"categories": ["email", "phone"]})
    text = "Call Jane at jane@example.com or +1 (415) 555-2671."

    spans = redaction_spans(text, policy, speech=True)

    assert [(text[span.start : span.end], span.category) for span in spans] == [
        ("jane@example.com", "email"),
        ("+1 (415) 555-2671", "phone"),
    ]


def test_redaction_spans_are_ordered_by_position_not_category():
    policy = RedactionPolicy.from_settings({"categories": ["phone", "email"]})
    text = "Call Jane at jane@example.com or +1 (415) 555-2671."

    spans = redaction_spans(text, policy, speech=True)

    assert [(text[span.start : span.end], span.category) for span in spans] == [
        ("jane@example.com", "email"),
        ("+1 (415) 555-2671", "phone"),
    ]


def test_redaction_spans_deduplicate_one_range_matched_by_two_rules():
    policy = RedactionPolicy.from_settings(
        {"categories": ["bank_account", "credit_card"]}
    )
    text = "Card 4111111111111111 on file."

    spans = redaction_spans(text, policy, speech=True)

    assert [(span.start, span.end) for span in spans] == [(5, 21)]


def test_literal_terms_are_redacted_case_insensitively():
    policy = RedactionPolicy.from_settings({"categories": [EMPLOYEE_RULE]})

    text, counts = redact_text("badge emp-1042 and EMP-9", policy)

    assert text == "badge [REDACTED:Employee ID] and [REDACTED:Employee ID]"
    assert counts == {"Employee ID": 2}


def test_literal_terms_do_not_match_inside_a_longer_word():
    policy = RedactionPolicy.from_settings(
        {"categories": [{"name": "Code", "terms": ["AB12"]}]}
    )

    text, counts = redact_text("XAB12 and AB12Y", policy)

    assert text == "XAB12 and AB12Y"
    assert counts == {}


def test_pattern_rules_are_redacted_and_counted():
    text, counts = redact_text(
        "write to jane.doe+tag@example.co.uk please",
        RedactionPolicy.from_settings({"categories": [EMAIL_RULE]}),
    )

    assert text == "write to [REDACTED:Email] please"
    assert counts == {"Email": 1}


def test_pattern_and_terms_are_applied_in_rule_order():
    policy = RedactionPolicy.from_settings(
        {"categories": [EMPLOYEE_RULE, EMAIL_RULE, PHONE_RULE]}
    )

    text, counts = redact_text(
        "EMP-1042 at jane@example.com, call +1 (415) 555-2671", policy
    )

    assert "EMP-1042" not in text
    assert "jane@example.com" not in text
    assert "555-2671" not in text
    assert counts == {"Employee ID": 1, "Email": 1, "Phone": 1}


def test_frames_redact_a_value_split_across_streamed_deltas():
    frames = [
        {"type": "delta", "output": "write to jane@"},
        {"type": "delta", "output": "example.com"},
        {"type": "tool-call", "name": "lookup", "arguments": {"email": "jane@example.com"}},
    ]

    redacted, counts = redact_frames(
        frames, RedactionPolicy.from_settings({"categories": [EMAIL_RULE]})
    )

    assert [frame.get("output") for frame in redacted[:2]] == ["", "write to [REDACTED:Email]"]
    assert redacted[2]["name"] == "lookup"
    assert redacted[2]["arguments"]["email"] == "[REDACTED:Email]"
    assert counts == {"Email": 2}


def test_frames_are_untouched_when_transcript_redaction_is_off():
    frames = [{"type": "delta", "output": "write to jane@example.com"}]

    redacted, counts = redact_frames(
        frames,
        RedactionPolicy.from_settings(
            {"transcriptEnabled": False, "categories": [EMAIL_RULE]}
        ),
    )

    assert redacted[0]["output"] == "write to jane@example.com"
    assert counts == {}


def test_redaction_audit_is_totalled_in_encounter_order():
    audit = redaction_audit({"Phone": 2, "Email": 1, "Zero": 0})

    assert audit == {"categories": {"Phone": 2, "Email": 1}, "total": 3}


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
            content="[REDACTED:Email]",
            message_metadata={"redaction": {"categories": {"Email": 1}, "total": 1}},
        ),
    ]

    payload = compose_transcript_payload(
        conversation,
        messages,
        RedactionPolicy.from_settings({"categories": [EMAIL_RULE, PHONE_RULE]}),
    )

    assert payload["transcript"][0]["content"] == "call me on [REDACTED:Phone]"
    assert payload["redaction"] == {
        "redacted": True,
        "categories": {"Phone": 1, "Email": 1},
        "total": 2,
        "source": "agent",
        "mode": "mask",
    }


def test_compose_payload_leaves_text_when_transcript_redaction_is_off():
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
    ]

    payload = compose_transcript_payload(
        conversation,
        messages,
        RedactionPolicy.from_settings(
            {"transcriptEnabled": False, "categories": [EMAIL_RULE]}
        ),
    )

    assert payload["transcript"][0]["content"] == "mail me at jane@example.com"
    assert payload["redaction"]["redacted"] is False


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
                {"enabled": True, "categories": [EMAIL_RULE]},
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
            redaction_policy=RedactionPolicy.from_settings({"categories": [EMAIL_RULE]}),
        )

        record = session.add.call_args.args[0]

        assert record.content == "mail me at [REDACTED:Email]"
        assert record.message_metadata["redaction"] == {
            "categories": {"Email": 1},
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
            redaction_policy=RedactionPolicy.from_settings({"categories": [EMAIL_RULE]}),
        )

        record = session.add.call_args.args[0]

        assert record.content == "mail me at [REDACTED:Email]"
        assert record.message_metadata["frames"][0]["output"] == "mail me at [REDACTED:Email]"
        assert record.message_metadata["redaction"] == {
            "categories": {"Email": 2},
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
            redaction_policy=RedactionPolicy.from_settings(
                {"categories": [EMAIL_RULE, PHONE_RULE]}
            ),
        )

        record = session.add.call_args.args[0]

        assert record.message_metadata["redaction"] == {
            "categories": {"Email": 1, "Phone": 1},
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
            content="mail [REDACTED:Email]",
            message_metadata={"redaction": {"categories": {"Email": 1}, "total": 1}},
        ),
    ]

    payload = compose_transcript_payload(
        conversation,
        messages,
        RedactionPolicy.from_settings({"categories": [EMAIL_RULE]}),
    )

    assert payload["redaction"]["categories"] == {"Email": 2}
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
            redaction_policy=RedactionPolicy.from_settings({"categories": [EMAIL_RULE]}),
        )

        record = session.add.call_args.args[0]

        assert "jane@example.com" not in json.dumps(record.message_metadata)
        assert record.message_metadata["redaction"]["categories"] == {"Email": 1}
        assert record.message_metadata["tool_calls"][0]["id"] == "call_1"

    asyncio.run(run())


def test_from_settings_accepts_pascal_case_categories():
    policy = RedactionPolicy.from_settings(
        {
            "enabled": True,
            "transcriptEnabled": True,
            "recordingEnabled": True,
            "categories": [
                {
                    "Name": "Email",
                    "Terms": ["jane@example.com"],
                    "Pattern": None,
                    "Enabled": True,
                }
            ],
        }
    )

    assert policy.active is True
    redacted, counts = redact_text("jane@example.com", policy)
    assert redacted == "[REDACTED:Email]"
    assert counts == {"Email": 1}


def test_redaction_modes_mask_partial_remove():
    base = {"categories": [EMAIL_RULE]}
    text = "mail jane@example.com"
    masked, _ = redact_text(text, RedactionPolicy.from_settings({**base, "mode": "mask"}))
    partial, _ = redact_text(text, RedactionPolicy.from_settings({**base, "mode": "partial_mask"}))
    removed, _ = redact_text(text, RedactionPolicy.from_settings({**base, "mode": "remove"}))
    assert masked == "mail [REDACTED:Email]"
    assert "jane@example.com" not in partial and "REDACTED:Email:" in partial
    assert removed == "mail "


def test_credit_card_requires_a_luhn_checksum():
    policy = RedactionPolicy.from_settings({"categories": ["credit_card"]})
    valid, counts = redact_text("card 4111 1111 1111 1111", policy)
    invalid, invalid_counts = redact_text("order 4111 1111 1111 1112", policy)
    assert counts == {"credit_card": 1}
    assert "4111 1111 1111 1111" not in valid
    assert invalid_counts == {}
    assert "4111 1111 1111 1112" in invalid


def test_iban_requires_a_mod97_checksum():
    policy = RedactionPolicy.from_settings({"categories": ["iban"]})
    valid, counts = redact_text("iban GB82 WEST 1234 5698 7654 32", policy)
    invalid, invalid_counts = redact_text("iban GB82 WEST 1234 5698 7654 33", policy)
    assert counts == {"iban": 1}
    assert "GB82" not in valid
    assert invalid_counts == {}
    assert "GB82 WEST 1234 5698 7654 33" in invalid


def test_ssn_rejects_invalid_area_groups():
    policy = RedactionPolicy.from_settings({"categories": ["ssn"]})
    valid, counts = redact_text("ssn 123-45-6789", policy)
    invalid, invalid_counts = redact_text("ssn 000-45-6789", policy)
    assert counts == {"ssn": 1}
    assert "123-45-6789" not in valid
    assert invalid_counts == {}
    assert "000-45-6789" in invalid


def test_nested_quantifier_patterns_are_rejected():
    nested = {"name": "Custom", "pattern": "(a+)+$", "terms": [], "enabled": True}
    plain = {"name": "Custom", "pattern": "(ab)+$", "terms": [], "enabled": True}
    assert RedactionPolicy.from_settings({"categories": [nested]}).rules == ()
    assert len(RedactionPolicy.from_settings({"categories": [plain]}).rules) == 1


def test_log_sanitization_redacts_common_secrets():
    from app.features.redaction import sanitize_log_text

    raw = "token=sk-abcdefghijklmnopqrstuvwxyz password=hunter2 otp: 123456 user=jane@example.com"
    sanitized = sanitize_log_text(raw)
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in sanitized
    assert "hunter2" not in sanitized
    assert "123456" not in sanitized
    assert "jane@example.com" not in sanitized


def test_transcript_policy_respects_user_assistant_toggles():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()
        policy = RedactionPolicy.from_settings(
            {
                "categories": [EMAIL_RULE],
                "conversation": {"user_messages": False, "assistant_messages": True, "transcripts": True},
            }
        )
        await save_message(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            message=HumanMessage(content="jane@example.com"),
            redaction_policy=policy,
        )
        user_record = session.add.call_args.args[0]
        assert user_record.content == "jane@example.com"

        session2 = AsyncMock()
        session2.add = MagicMock()
        await save_message(
            session=session2,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            message=AIMessage(content="jane@example.com"),
            redaction_policy=policy,
        )
        ai_record = session2.add.call_args.args[0]
        assert ai_record.content == "[REDACTED:Email]"

    asyncio.run(run())

def test_session_events_emit_live_transcripts_unredacted_but_redact_tool_payloads():
    from voice_agent.events import VoiceSessionEvents

    published = []
    events = VoiceSessionEvents(
        "conversation-1",
        publish=published.append,
        redaction_policy=RedactionPolicy.from_settings({"categories": [EMAIL_RULE]}),
    )

    events.caller_transcript("mail jane@example.com")
    events.tool_call({"email": "jane@example.com", "id": "tool-1"})

    assert published[0]["text"] == "mail jane@example.com"
    assert published[1]["tool"]["email"] == "[REDACTED:Email]"
    assert published[1]["tool"]["id"] == "tool-1"


def test_session_events_tool_payloads_follow_transcript_toggle():
    from voice_agent.events import VoiceSessionEvents

    published = []
    events = VoiceSessionEvents(
        "conversation-1",
        publish=published.append,
        redaction_policy=RedactionPolicy.from_settings(
            {"transcriptEnabled": False, "categories": [EMAIL_RULE]}
        ),
    )

    events.tool_call({"email": "jane@example.com", "id": "tool-1"})

    assert published[0]["tool"]["email"] == "jane@example.com"
    assert published[0]["tool"]["id"] == "tool-1"
