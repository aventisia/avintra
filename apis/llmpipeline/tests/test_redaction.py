"""Redaction policy, stored transcript audit, webhook, and log sanitization.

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
    add_counts,
    redact_frames_with_values,
    redact_structure_with_values,
    redact_values,
    redacted_update,
    redaction_audit,
    redaction_marker,
    redaction_summary,
    sanitize_log_text,
    sanitize_log_value,
    search_text,
)
from app.features.redaction.ai_detector import AiRedaction

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")

AI_BLOCK = {"provider": "openai", "model": "gpt-4o-mini"}


def _user() -> User:
    return User(
        user_id=USER_ID,
        username="tester",
        roles=[],
        tenant_id=TENANT_ID,
    )


def test_missing_settings_protect_nothing():
    policy = RedactionPolicy.from_settings(None)

    assert policy.ai_active is False
    assert policy.recording_active is False
    assert policy.categories == ()


def test_empty_categories_protect_nothing():
    policy = RedactionPolicy.from_settings(
        {"enabled": True, "categories": [], "ai": AI_BLOCK}
    )

    assert policy.ai_active is False
    assert policy.recording_required is False
    assert policy.categories == ()


def test_legacy_entities_become_category_names():
    policy = RedactionPolicy.from_settings(
        {"entities": {"email": True, "phone": False}}
    )

    assert policy.categories == ("email",)


def test_empty_legacy_entities_protect_nothing():
    policy = RedactionPolicy.from_settings({"entities": {}, "ai": AI_BLOCK})

    assert policy.categories == ()
    assert policy.ai_active is False


def test_categories_are_not_collapsed_by_alias():
    policy = RedactionPolicy.from_settings(
        {
            "categories": [{"name": "Email"}, {"name": "Email Address"}],
            "ai": AI_BLOCK,
        }
    )

    assert policy.categories == ("Email", "Email Address")


def test_agent_policy_ignores_pattern_and_terms_fields():
    policy = RedactionPolicy.from_settings(
        {
            "categories": [
                {
                    "name": "Employee ID",
                    "pattern": r"\bEMP-\d+\b",
                    "terms": ["badge"],
                }
            ],
            "ai": AI_BLOCK,
        }
    )

    assert policy.categories == ("Employee ID",)


def test_categories_keep_human_readable_names_and_drop_duplicates():
    policy = RedactionPolicy.from_settings(
        {
            "categories": [
                {"name": "  Email Address  "},
                {"name": "email address"},
                {"name": "Bank Account Number"},
                {"name": ""},
                {"name": "x" * 41},
            ],
            "ai": AI_BLOCK,
        }
    )

    assert policy.categories == ("Email Address", "Bank Account Number")
    assert policy.ai_active is True


def test_child_switches_disable_their_own_path():
    transcript_off = RedactionPolicy.from_settings(
        {
            "transcriptEnabled": False,
            "categories": [{"name": "Email"}],
            "ai": AI_BLOCK,
        }
    )
    recording_off = RedactionPolicy.from_settings(
        {
            "recordingEnabled": False,
            "categories": [{"name": "Email"}],
            "ai": AI_BLOCK,
        }
    )

    assert transcript_off.ai_active is False
    assert transcript_off.recording_active is True
    assert recording_off.ai_active is True
    assert recording_off.recording_active is False


def test_redaction_values_use_one_pass_and_keep_configured_labels():
    redacted, counts = redact_values(
        "Jane called Jane",
        [("person", "Jane"), ("person", "person")],
        mode="mask",
    )

    assert redacted == "[REDACTED:person] called [REDACTED:person]"
    assert counts == {"person": 2}


def test_overlapping_values_keep_their_longest_tail():
    redacted, counts = redact_values(
        "Call Jane Doe now",
        [("person", "Jane"), ("person", "Jane Doe")],
        mode="mask",
    )

    assert redacted == "Call [REDACTED:person] now"
    assert counts == {"person": 1}


def test_redaction_modes_mask_partial_and_remove():
    values = [("Email Address", "jane@example.com")]

    masked, _ = redact_values("mail jane@example.com", values, mode="mask")
    partial, _ = redact_values("mail jane@example.com", values, mode="partial_mask")
    removed, _ = redact_values("mail jane@example.com", values, mode="remove")

    assert masked == "mail [REDACTED:Email Address]"
    assert partial == "mail [REDACTED:Email Address:***om]"
    assert removed == "mail "


def test_redaction_marker_matches_the_ai_path():
    assert (
        redaction_marker("Email Address", "jane@example.com", mode="mask")
        == "[REDACTED:Email Address]"
    )
    assert (
        redaction_marker("Email Address", "jane@example.com", mode="partial_mask")
        == "[REDACTED:Email Address:***om]"
    )


def test_redaction_audit_is_totalled_in_encounter_order():
    audit = redaction_audit({"Phone": 2, "Email": 1, "Zero": 0})

    assert audit == {"categories": {"Phone": 2, "Email": 1}, "total": 3}


def test_redaction_summary_uses_the_policy_source_and_mode():
    policy = RedactionPolicy.from_settings(
        {"categories": [{"name": "Email"}], "mode": "partial_mask", "ai": AI_BLOCK}
    )

    summary = redaction_summary({"Email": 2}, policy)

    assert summary == {
        "redacted": True,
        "categories": {"Email": 2},
        "total": 2,
        "source": "agent",
        "mode": "partial_mask",
    }


def test_add_counts_skips_zero_and_merges_categories():
    assert add_counts({"Email": 1, "Phone": 0}, {"Email": 2}) == {
        "Email": 3
    }


def test_frames_redact_a_value_split_across_streamed_deltas():
    frames = [
        {"type": "delta", "output": "write to jane@"},
        {"type": "delta", "output": "example.com"},
        {"type": "tool-call", "name": "lookup", "arguments": {"email": "jane@example.com"}},
    ]

    redacted = redact_frames_with_values(
        frames,
        [("Email", "jane@example.com")],
        mode="mask",
    )

    assert [frame.get("output") for frame in redacted[:2]] == [
        "",
        "write to [REDACTED:Email]",
    ]
    assert redacted[2]["name"] == "lookup"
    assert redacted[2]["arguments"]["email"] == "[REDACTED:Email]"


def test_structure_redaction_redacts_matching_values_under_any_key():
    payload = {
        "id": "jane@example.com",
        "name": "lookup",
        "arguments": {
            "email": "jane@example.com",
            "name": "Jane Doe",
        },
    }

    counts = redact_structure_with_values(
        payload,
        [("Email", "jane@example.com"), ("Person Name", "Jane Doe")],
        "mask",
    )

    assert payload["id"] == "[REDACTED:Email]"
    assert payload["name"] == "lookup"
    assert payload["arguments"]["email"] == "[REDACTED:Email]"
    assert payload["arguments"]["name"] == "[REDACTED:Person Name]"
    assert counts == {"Email": 2, "Person Name": 1}


def test_save_message_leaves_content_for_the_ai_batcher():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()

        await save_message(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            message=HumanMessage(content="mail me at jane@example.com"),
        )

        record = session.add.call_args.args[0]

        assert record.content == "mail me at jane@example.com"
        assert record.message_metadata is None

    asyncio.run(run())


def test_save_transcript_leaves_frames_for_the_ai_batcher():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()

        await save_transcript(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            content="mail me at jane@example.com",
            frames=[{"type": "delta", "output": "mail me at jane@example.com"}],
        )

        record = session.add.call_args.args[0]

        assert record.content == "mail me at jane@example.com"
        assert (
            record.message_metadata["frames"][0]["output"]
            == "mail me at jane@example.com"
        )
        assert "redaction" not in record.message_metadata

    asyncio.run(run())


def test_save_message_marks_a_voice_row_pending_until_redacted():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()
        redaction = {"categories": [{"name": "Email"}], "ai": AI_BLOCK}

        await save_message(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            message=HumanMessage(content="mail me at jane@example.com"),
            redaction=redaction,
            redaction_env_type="prod",
        )

        record = session.add.call_args.args[0]

        assert record.message_metadata["redaction"] == {
            "status": "pending",
            "policy": redaction,
            "envType": "prod",
        }

    asyncio.run(run())


def test_save_transcript_leaves_a_disabled_role_unmarked():
    async def run() -> None:
        session = AsyncMock()
        session.add = MagicMock()
        redaction = {
            "categories": [{"name": "Email"}],
            "ai": AI_BLOCK,
            "conversation": {"assistant_messages": False},
        }

        await save_transcript(
            session=session,
            tenant_id=TENANT_ID,
            conversation_id=CONVERSATION_ID,
            content="mail me at jane@example.com",
            frames=[{"type": "delta", "output": "mail me at jane@example.com"}],
            redaction=redaction,
        )

        record = session.add.call_args.args[0]

        assert "redaction" not in record.message_metadata

    asyncio.run(run())


def test_compose_payload_reads_stored_audit_without_re_redacting():
    conversation = SimpleNamespace(
        id=UUID(CONVERSATION_ID),
        flow_version_id=FLOW_VERSION_ID,
    )
    messages = [
        SimpleNamespace(
            role="user",
            content="call me on [REDACTED:Phone Number]",
            message_metadata={
                "redaction": {"categories": {"Phone Number": 1}, "total": 1}
            },
        ),
        SimpleNamespace(
            role="assistant",
            content="[REDACTED:Bank Account Number] is active",
            message_metadata={
                "redaction": {
                    "categories": {"Bank Account Number": 1},
                    "total": 1,
                }
            },
        ),
    ]

    payload = compose_transcript_payload(
        conversation,
        messages,
        RedactionPolicy.from_settings(
            {"categories": [{"name": "Phone Number"}], "ai": AI_BLOCK}
        ),
    )

    assert payload["transcript"][0]["content"] == "call me on [REDACTED:Phone Number]"
    assert payload["redaction"] == {
        "redacted": True,
        "categories": {"Phone Number": 1, "Bank Account Number": 1},
        "total": 2,
        "source": "agent",
        "mode": "mask",
    }


def test_compose_payload_reports_no_redaction_without_stored_audit():
    conversation = SimpleNamespace(
        id=UUID(CONVERSATION_ID),
        flow_version_id=FLOW_VERSION_ID,
    )
    messages = [
        SimpleNamespace(
            role="user",
            content="plain text",
            message_metadata=None,
        ),
    ]

    payload = compose_transcript_payload(conversation, messages)

    assert payload["transcript"][0]["content"] == "plain text"
    assert payload["redaction"]["redacted"] is False


def test_send_webhook_redacts_rows_the_batcher_missed():
    class StubDetector:
        def __init__(self, *args, **kwargs):
            pass

        async def redact(self, records):
            return [
                AiRedaction(
                    record.replace("jane@example.com", "[REDACTED:Email]"),
                    {"Email": 1} if "jane@example.com" in record else {},
                    (("Email", "jane@example.com"),)
                    if "jane@example.com" in record
                    else (),
                )
                for record in records
            ]

    async def run() -> None:
        conversation = SimpleNamespace(
            id=UUID(CONVERSATION_ID),
            flow_version_id=FLOW_VERSION_ID,
        )
        conversation_result = MagicMock()
        conversation_result.scalar_one_or_none.return_value = conversation
        message_result = MagicMock()
        message_result.scalars.return_value.all.return_value = [
            SimpleNamespace(
                id=UUID("66666666-6666-6666-6666-666666666666"),
                conversation_id=UUID(CONVERSATION_ID),
                role="user",
                content="mail jane@example.com",
                message_metadata=None,
            )
        ]
        update_result = MagicMock(rowcount=1)
        session = AsyncMock()
        session.execute.side_effect = [
            conversation_result,
            message_result,
            update_result,
        ]
        deliver = AsyncMock(return_value=True)

        with (
            patch(
                "app.features.langgraph.services.transcript_webhook_service.AiPiiDetector",
                StubDetector,
            ),
            patch(
                "app.features.langgraph.services.transcript_webhook_service.deliver_transcript_webhook",
                new=deliver,
            ),
        ):
            delivered = await send_transcript_webhook(
                session,
                CONVERSATION_ID,
                "https://example.com/hook",
                _user(),
                {"categories": [{"name": "Email"}], "ai": AI_BLOCK},
            )

        assert delivered is True
        payload = deliver.call_args.args[1]
        assert payload["transcript"][0]["content"] == "mail [REDACTED:Email]"
        assert payload["redaction"]["categories"] == {"Email": 1}
        patch_body = json.loads(session.execute.call_args_list[-1].args[1]["patch"])
        assert patch_body["redaction"]["status"] == "redacted"

    asyncio.run(run())


def test_send_webhook_redacts_a_pending_row_with_its_saved_policy():
    class StubDetector:
        def __init__(self, *args, **kwargs):
            pass

        async def redact(self, records):
            return [
                AiRedaction(
                    record.replace("jane@example.com", "[REDACTED:Email]"),
                    {"Email": 1},
                    (("Email", "jane@example.com"),),
                )
                for record in records
            ]

    async def run() -> None:
        conversation = SimpleNamespace(
            id=UUID(CONVERSATION_ID),
            flow_version_id=FLOW_VERSION_ID,
        )
        conversation_result = MagicMock()
        conversation_result.scalar_one_or_none.return_value = conversation
        message_result = MagicMock()
        message_result.scalars.return_value.all.return_value = [
            SimpleNamespace(
                id=UUID("66666666-6666-6666-6666-666666666666"),
                conversation_id=UUID(CONVERSATION_ID),
                role="user",
                content="mail jane@example.com",
                message_metadata={
                    "redaction": {
                        "status": "pending",
                        "policy": {
                            "categories": [{"name": "Email"}],
                            "ai": AI_BLOCK,
                        },
                        "envType": "dev",
                    }
                },
            )
        ]
        update_result = MagicMock(rowcount=1)
        session = AsyncMock()
        session.execute.side_effect = [
            conversation_result,
            message_result,
            update_result,
        ]
        deliver = AsyncMock(return_value=True)

        with (
            patch(
                "app.features.langgraph.services.transcript_webhook_service.AiPiiDetector",
                StubDetector,
            ),
            patch(
                "app.features.langgraph.services.transcript_webhook_service.deliver_transcript_webhook",
                new=deliver,
            ),
        ):
            delivered = await send_transcript_webhook(
                session,
                CONVERSATION_ID,
                "https://example.com/hook",
                _user(),
                {"enabled": False},
            )

        assert delivered is True
        payload = deliver.call_args.args[1]
        assert payload["transcript"][0]["content"] == "mail [REDACTED:Email]"

    asyncio.run(run())


def test_send_webhook_skips_internal_carrier_but_delivers_annotations():
    async def run() -> None:
        conversation = SimpleNamespace(
            id=UUID(CONVERSATION_ID),
            flow_version_id=FLOW_VERSION_ID,
        )
        conversation_result = MagicMock()
        conversation_result.scalar_one_or_none.return_value = conversation
        message_result = MagicMock()
        message_result.scalars.return_value.all.return_value = [
            SimpleNamespace(
                id=UUID("66666666-6666-6666-6666-666666666666"),
                conversation_id=UUID(CONVERSATION_ID),
                role="system",
                content="",
                message_metadata={"voice_history": {"internal": True}},
            ),
            SimpleNamespace(
                id=UUID("77777777-7777-7777-7777-777777777777"),
                conversation_id=UUID(CONVERSATION_ID),
                role="assistant",
                content="Half an answer",
                message_metadata={
                    "voice_history": {"kind": "annotations", "interrupted": True}
                },
            ),
        ]
        session = AsyncMock()
        session.execute.side_effect = [conversation_result, message_result]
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
                {"enabled": True, "categories": []},
            )

        assert delivered is True
        payload = deliver.call_args.args[1]
        assert payload["message_count"] == 1
        assert payload["transcript"][0]["content"] == "Half an answer"
        assert payload["transcript"][0]["voice_history"] == {"interrupted": True}

    asyncio.run(run())


def test_send_webhook_skips_delivery_when_redaction_fails():
    class FailingDetector:
        def __init__(self, *args, **kwargs):
            pass

        async def redact(self, records):
            raise RuntimeError("model_unavailable")

    async def run() -> None:
        conversation = SimpleNamespace(
            id=UUID(CONVERSATION_ID),
            flow_version_id=FLOW_VERSION_ID,
        )
        conversation_result = MagicMock()
        conversation_result.scalar_one_or_none.return_value = conversation
        message_result = MagicMock()
        message_result.scalars.return_value.all.return_value = [
            SimpleNamespace(
                role="user",
                content="mail jane@example.com",
                message_metadata=None,
            )
        ]
        session = AsyncMock()
        session.execute.side_effect = [conversation_result, message_result]
        deliver = AsyncMock(return_value=True)

        with (
            patch(
                "app.features.langgraph.services.transcript_webhook_service.AiPiiDetector",
                FailingDetector,
            ),
            patch(
                "app.features.langgraph.services.transcript_webhook_service.deliver_transcript_webhook",
                new=deliver,
            ),
        ):
            delivered = await send_transcript_webhook(
                session,
                CONVERSATION_ID,
                "https://example.com/hook",
                _user(),
                {"categories": [{"name": "Email"}], "ai": AI_BLOCK},
            )

        assert delivered is False
        deliver.assert_not_awaited()

    asyncio.run(run())


def test_send_webhook_skips_delivery_when_categories_have_no_model():
    async def run() -> None:
        conversation = SimpleNamespace(
            id=UUID(CONVERSATION_ID),
            flow_version_id=FLOW_VERSION_ID,
        )
        conversation_result = MagicMock()
        conversation_result.scalar_one_or_none.return_value = conversation
        message_result = MagicMock()
        message_result.scalars.return_value.all.return_value = [
            SimpleNamespace(
                id=UUID("66666666-6666-6666-6666-666666666666"),
                conversation_id=UUID(CONVERSATION_ID),
                role="user",
                content="mail jane@example.com",
                message_metadata=None,
            )
        ]
        session = AsyncMock()
        session.execute.side_effect = [conversation_result, message_result]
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
                {"enabled": True, "categories": [{"name": "Email"}]},
            )

        assert delivered is False
        deliver.assert_not_awaited()

    asyncio.run(run())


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
                {"enabled": True, "categories": []},
            )

        assert delivered is True
        sql = str(session.execute.call_args_list[0].args[0])

        assert '"run_Conversations"."TenantId"' in sql
        assert '"run_Conversations"."UserId"' in sql

    asyncio.run(run())


def test_send_webhook_passes_the_signing_secret_to_delivery():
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
                {"enabled": True, "categories": []},
                "super-secret-signing-key",
            )

        assert delivered is True
        assert deliver.call_args.kwargs["secret"] == "super-secret-signing-key"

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


def test_log_sanitization_redacts_common_secrets():
    raw = (
        "token=sk-abcdefghijklmnopqrstuvwxyz password=hunter2 "
        "otp: 123456 user=jane@example.com card 4111111111111111"
    )
    sanitized = sanitize_log_text(raw)

    assert "sk-abcdefghijklmnopqrstuvwxyz" not in sanitized
    assert "hunter2" not in sanitized
    assert "123456" not in sanitized
    assert "jane@example.com" not in sanitized
    assert "4111111111111111" not in sanitized


def test_log_sanitization_redacts_upi_account_and_passport():
    raw = "pay rahul@okbank account 123456789012 passport A1234567"

    sanitized = sanitize_log_text(raw)

    assert "rahul@okbank" not in sanitized
    assert "123456789012" not in sanitized
    assert "A1234567" not in sanitized


def test_session_events_mask_tool_payload_secrets():
    from voice_agent.events import VoiceSessionEvents

    published = []
    events = VoiceSessionEvents("conversation-1", publish=published.append)

    events.tool_call({"email": "jane@example.com", "id": "tool-1"})

    assert published[0]["tool"]["email"].startswith("[REDACTED")
    assert published[0]["tool"]["id"] == "tool-1"


def test_log_sanitizer_still_masks_structured_secret_values():
    sanitized = sanitize_log_value(
        {
            "authorization": "Bearer abc",
            "nested": {"otp": "123456", "email": "jane@example.com"},
        }
    )

    assert sanitized["authorization"] == "[REDACTED]"
    assert sanitized["nested"]["otp"] == "[REDACTED]"
    assert sanitized["nested"]["email"].startswith("[REDACTED")


def test_log_sanitizer_masks_bytes_and_arbitrary_objects():
    sanitized = sanitize_log_value(
        {"raw": b"mail jane@example.com", "obj": SimpleNamespace(name="jane@example.com")}
    )

    assert "jane@example.com" not in sanitized["raw"]
    assert "jane@example.com" not in sanitized["obj"]


def test_tool_call_metadata_is_not_regex_redacted_before_the_batcher():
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
        )

        record = session.add.call_args.args[0]

        assert "jane@example.com" in json.dumps(record.message_metadata)
        assert record.message_metadata["tool_calls"][0]["id"] == "call_1"

    asyncio.run(run())


def test_detector_prompt_covers_values_dictated_in_pieces():
    from app.features.redaction.ai_detector import _system_prompt

    prompt = _system_prompt(("phone",))

    assert "split across several short records" in prompt


def test_log_sanitizer_masks_underscore_prefixed_provider_keys():
    key = "sk_" + "c" * 32

    assert key not in sanitize_log_text(f"voice catalog failed for {key}")


def test_log_sanitizer_masks_the_value_of_an_illegal_header_error():
    secret = "not-a-known-prefix-key  "
    sanitized = sanitize_log_text(f"Illegal header value b'{secret}'")

    assert "not-a-known-prefix-key" not in sanitized
    assert sanitized.startswith("Illegal header value ")


def test_redacted_update_masks_dict_tool_args_and_merges_counts():
    from uuid import uuid4

    policy = RedactionPolicy.from_settings(
        {"categories": [{"name": "Email"}], "ai": AI_BLOCK}
    )
    metadata = {
        "voice_history": {
            "schemaVersion": 1,
            "kind": "annotations",
            "toolArgs": {"email": "jane@example.com"},
        }
    }

    update = redacted_update(
        uuid4(),
        uuid4(),
        "mail jane@example.com",
        metadata,
        (("Email", "jane@example.com"),),
        policy,
    )

    assert update.content == "mail [REDACTED:Email]"
    assert update.patch["voice_history"]["toolArgs"] == {
        "email": "[REDACTED:Email]"
    }
    assert update.patch["redaction"]["categories"] == {"Email": 2}
    assert metadata["voice_history"]["toolArgs"] == {"email": "jane@example.com"}


def test_redacted_update_masks_list_and_str_tool_args():
    from uuid import uuid4

    policy = RedactionPolicy.from_settings(
        {"categories": [{"name": "Email"}], "ai": AI_BLOCK}
    )

    list_update = redacted_update(
        uuid4(),
        uuid4(),
        "mail jane@example.com",
        {"voice_history": {"kind": "annotations", "toolArgs": ["jane@example.com"]}},
        (("Email", "jane@example.com"),),
        policy,
    )
    assert list_update.patch["voice_history"]["toolArgs"] == ["[REDACTED:Email]"]

    str_update = redacted_update(
        uuid4(),
        uuid4(),
        "mail jane@example.com",
        {"voice_history": {"kind": "annotations", "toolArgs": "jane@example.com"}},
        (("Email", "jane@example.com"),),
        policy,
    )
    assert str_update.patch["voice_history"]["toolArgs"] == "[REDACTED:Email]"


def test_search_text_is_bounded():
    long_args = {"toolArgs": {"blob": "x" * 20000}}
    text = search_text("hi", {"voice_history": long_args, "agent": {"id": "a"}})

    assert len(text) <= 8000
    assert text.startswith("hi")
