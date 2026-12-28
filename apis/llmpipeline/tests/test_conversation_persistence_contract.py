"""Conversation identity and channel persistence contract tests."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.features.auth.authenticated_user import User
from app.features.langgraph.checkpoint.models import Conversation
from app.features.langgraph.checkpoint.persistence import (
    _message_content,
    attach_voice_call_analysis,
    attach_voice_call_end,
    attach_voice_turn_timing,
    ensure_conversation,
    load_messages,
    save_message,
    update_conversation_status,
)
from app.features.langgraph.services.conversation_service import ConversationService
from app.features.llm_providers.llm_kb_retrieval import kb_lookup_failed_context
from app.features.llm_providers.llm_providers_schemas import LLMRequest


TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
FLOW_ID = "33333333-3333-3333-3333-333333333333"
FLOW_VERSION_ID = "44444444-4444-4444-4444-444444444444"
CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"


def _user() -> User:
    return User(
        user_id=USER_ID,
        username="tester",
        email="tester@example.com",
        roles=[],
        tenant_id=TENANT_ID,
    )


def _request(**overrides) -> LLMRequest:
    payload = {
        "provider": "openai",
        "model": "gpt-4o-mini",
        "input": "hello",
        "ref_id": FLOW_ID,
    }
    payload.update(overrides)
    return LLMRequest(**payload)


def test_persisted_user_message_drops_injected_kb_context():
    content = (
        "[Knowledge Base Context]\nrefunds take 30 days\n"
        "[/Knowledge Base Context]\n\n"
        "what is the refund policy?"
    )

    assert (
        _message_content(HumanMessage(content=content))
        == "what is the refund policy?"
    )


def test_persisted_user_message_keeps_unclosed_kb_block():
    content = "[Knowledge Base Context]\nrefunds take 30 days\nwhat now?"

    assert _message_content(HumanMessage(content=content)) == content


def test_persisted_user_message_drops_a_kb_only_turn():
    content = "[Knowledge Base Context]\nrefunds take 30 days\n[/Knowledge Base Context]"

    assert _message_content(HumanMessage(content=content)) == ""


def test_persisted_user_message_drops_the_kb_lookup_failure_note():
    content = f"{kb_lookup_failed_context()}\n\nwhat is the refund policy?"

    assert (
        _message_content(HumanMessage(content=content))
        == "what is the refund policy?"
    )


def test_persisted_user_message_drops_kb_context_from_list_content():
    content = [
        {"type": "text", "text": "[Knowledge Base Context]\nfact\n[/Knowledge Base Context]\n"},
        {"type": "text", "text": "hello"},
    ]

    assert _message_content(HumanMessage(content=content)) == "hello"


def test_persisted_assistant_message_keeps_a_kb_marker_it_mentions():
    content = "The [Knowledge Base Context] block is model-only."

    assert _message_content(AIMessage(content=content)) == content


def test_conversation_service_does_not_save_system_messages():
    async def run() -> None:
        db_session = AsyncMock()
        service = ConversationService()

        with (
            patch(
                "app.features.langgraph.services.conversation_service.ensure_conversation",
                new=AsyncMock(),
            ) as ensure,
            patch(
                "app.features.langgraph.services.conversation_service._save_message",
                new=AsyncMock(),
            ) as save,
        ):
            await service.save_message(
                db_session=db_session,
                request=_request(),
                user=_user(),
                conversation_id=CONVERSATION_ID,
                message=SystemMessage(content="agent instructions"),
            )

        ensure.assert_not_awaited()
        save.assert_not_awaited()

    asyncio.run(run())


def test_db_writer_rejects_system_messages():
    async def run() -> None:
        session = AsyncMock()

        await save_message(
            session,
            uuid4(),
            CONVERSATION_ID,
            SystemMessage(content="agent instructions"),
        )

        session.add.assert_not_called()

    asyncio.run(run())


def test_load_messages_skips_stored_system_prompts():
    async def run() -> None:
        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            SimpleNamespace(
                id=uuid4(),
                role="user",
                content="hi",
                message_metadata={"message_id": "user-1"},
            ),
            SimpleNamespace(
                id=uuid4(),
                role="system",
                content="agent instructions",
                message_metadata={"message_id": "system-1"},
            ),
            SimpleNamespace(
                id=uuid4(),
                role="assistant",
                content="hello",
                message_metadata={"message_id": "assistant-1"},
            ),
        ]
        session = AsyncMock()
        session.execute.return_value = result

        messages = await load_messages(session, CONVERSATION_ID)

        assert [message.type for message in messages] == ["human", "ai"]

    asyncio.run(run())


def test_conversation_service_prefers_flow_version_and_channel():
    async def run() -> None:
        db_session = AsyncMock()
        request = _request(flow_version_id=FLOW_VERSION_ID, channel="voice")
        service = ConversationService()

        with (
            patch(
                "app.features.langgraph.services.conversation_service.ensure_conversation",
                new=AsyncMock(),
            ) as ensure,
            patch(
                "app.features.langgraph.services.conversation_service._save_message",
                new=AsyncMock(),
            ),
        ):
            await service.save_message(
                db_session=db_session,
                request=request,
                user=_user(),
                conversation_id=CONVERSATION_ID,
                message=HumanMessage(content="hello"),
            )

        assert ensure.call_args.kwargs["flow_version_id"] == FLOW_VERSION_ID
        assert ensure.call_args.kwargs["channel"] == "voice"

    asyncio.run(run())


def test_conversation_service_falls_back_to_parent_flow_for_legacy_chat():
    async def run() -> None:
        db_session = AsyncMock()
        service = ConversationService()

        with (
            patch(
                "app.features.langgraph.services.conversation_service.ensure_conversation",
                new=AsyncMock(),
            ) as ensure,
            patch(
                "app.features.langgraph.services.conversation_service._save_message",
                new=AsyncMock(),
            ),
        ):
            await service.save_message(
                db_session=db_session,
                request=_request(),
                user=_user(),
                conversation_id=CONVERSATION_ID,
                message=HumanMessage(content="hello"),
            )

        assert ensure.call_args.kwargs["flow_version_id"] == FLOW_ID
        assert ensure.call_args.kwargs["channel"] == "chat"

    asyncio.run(run())


def test_voice_request_without_flow_version_never_records_the_parent_flow():
    async def run() -> None:
        db_session = AsyncMock()

        with (
            patch(
                "app.features.langgraph.services.conversation_service.ensure_conversation",
                new=AsyncMock(),
            ) as ensure,
            patch(
                "app.features.langgraph.services.conversation_service._save_message",
                new=AsyncMock(),
            ),
        ):
            await ConversationService().save_message(
                db_session=db_session,
                request=_request(is_voice_agent=True, channel="voice"),
                user=_user(),
                conversation_id=CONVERSATION_ID,
                message=HumanMessage(content="hello"),
            )

        assert ensure.call_args.kwargs["flow_version_id"] == ""

    asyncio.run(run())


def test_existing_conversation_channel_is_not_overwritten():
    async def run() -> None:
        existing = SimpleNamespace(
            channel="chat", tenant_id=TENANT_ID, user_id=USER_ID
        )
        result = MagicMock()
        result.scalar_one_or_none.return_value = existing
        session = AsyncMock()
        session.execute.return_value = result

        await ensure_conversation(
            session=session,
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            conversation_id=CONVERSATION_ID,
            flow_version_id=FLOW_VERSION_ID,
            channel="voice",
            audit_user_id=USER_ID,
        )

        assert existing.channel == "chat"
        session.add.assert_not_called()

    asyncio.run(run())


def test_existing_conversation_owned_by_another_person_is_not_appended_to():
    async def run() -> None:
        existing = SimpleNamespace(
            channel="chat", tenant_id=TENANT_ID, user_id=uuid4()
        )
        result = MagicMock()
        result.scalar_one_or_none.return_value = existing
        session = AsyncMock()
        session.execute.return_value = result

        with pytest.raises(PermissionError):
            await ensure_conversation(
                session=session,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                conversation_id=CONVERSATION_ID,
                flow_version_id=FLOW_VERSION_ID,
                channel="chat",
                audit_user_id=USER_ID,
            )

        session.add.assert_not_called()
        session.flush.assert_not_awaited()

    asyncio.run(run())


def test_voice_turn_timing_merges_into_the_latest_assistant_transcript():
    async def run() -> None:
        record = SimpleNamespace(
            message_metadata={
                "ui_transcript": True,
                "frames": [{"type": "delta", "output": "Hi"}],
                "usage_metadata": {"input_tokens": 4},
            }
        )
        result = MagicMock()
        result.scalar_one_or_none.return_value = record
        session = AsyncMock()
        session.execute.return_value = result

        updated = await attach_voice_turn_timing(
            session=session,
            conversation_id=CONVERSATION_ID,
            timing={
                "stt_ms": 90,
                "llm_first_token_ms": 120,
                "tts_first_audio_ms": 300,
                "turn_total_ms": 700,
            },
        )

        assert updated is True
        assert record.message_metadata["ui_transcript"] is True
        assert record.message_metadata["frames"] == [{"type": "delta", "output": "Hi"}]
        assert record.message_metadata["usage_metadata"] == {"input_tokens": 4}
        assert record.message_metadata["voice_turn_timing"]["tts_first_audio_ms"] == 300

        record.message_metadata = {
            "ui_transcript": True,
            "voice_turn_timing": {"stt_ms": 1},
        }
        updated = await attach_voice_turn_timing(
            session=session,
            conversation_id=CONVERSATION_ID,
            timing={"stt_ms": 999},
        )

        assert updated is False
        assert record.message_metadata["voice_turn_timing"] == {"stt_ms": 1}

    asyncio.run(run())


def test_handover_divider_lands_on_the_first_visible_assistant_row():
    async def run() -> None:
        saved: list[dict | None] = []

        async def fake_save(**kwargs) -> None:
            saved.append(kwargs["metadata"])

        agent = {
            "id": "flow-manager",
            "name": "Billing Manager",
            "versionId": "version-manager",
            "role": "manager",
            "depth": 1,
        }
        divider = {"requestId": "request-1", "reason": "billing"}
        request = _request(
            is_voice_agent=True,
            channel="voice",
            agent_metadata=agent,
            handover_row_metadata=divider,
        )
        service = ConversationService()

        with (
            patch(
                "app.features.langgraph.services.conversation_service.ensure_conversation",
                new=AsyncMock(),
            ),
            patch(
                "app.features.langgraph.services.conversation_service._save_message",
                new=AsyncMock(side_effect=fake_save),
            ),
        ):
            for message in (
                HumanMessage(content="I need a refund"),
                AIMessage(content=""),
                AIMessage(content="I can refund that."),
                AIMessage(content="Anything else?"),
            ):
                await service.save_message(
                    db_session=AsyncMock(),
                    request=request,
                    user=_user(),
                    conversation_id=CONVERSATION_ID,
                    message=message,
                )

        assert saved[0] == {"agent": agent}
        assert saved[1] == {"agent": agent}
        assert saved[2] == {"agent": agent, "voice_handover": divider}
        assert saved[3] == {"agent": agent}
        assert request.handover_row_metadata is None

    asyncio.run(run())


def test_voice_call_end_merges_into_the_session_row_and_keeps_its_config():
    async def run() -> None:
        history = {"internal": True, "kind": "session", "config": {"agentName": "A"}}
        record = SimpleNamespace(message_metadata={"voice_history": history})
        result = MagicMock()
        result.scalar_one_or_none.return_value = record
        session = AsyncMock()
        session.execute.return_value = result

        for end in ({"reason": "max_duration"}, {"usage": {"inputTokens": 5}}):
            assert await attach_voice_call_end(session, CONVERSATION_ID, end) is True

        assert record.message_metadata["voice_history"] == {
            **history,
            "end": {"reason": "max_duration", "usage": {"inputTokens": 5}},
        }
        assert "end" not in history

        for analysis in ({"status": "pending", "startedAt": "now"}, {"status": "completed"}):
            await attach_voice_call_analysis(session, CONVERSATION_ID, analysis)
        stored = record.message_metadata["voice_history"]
        assert stored["analysis"] == {"status": "completed", "startedAt": "now"}
        assert stored["end"]["reason"] == "max_duration"

        result.scalar_one_or_none.return_value = None
        assert await attach_voice_call_end(session, CONVERSATION_ID, {}) is False

    asyncio.run(run())


def test_terminal_conversation_status_is_written_once():
    async def run() -> None:
        conversation = SimpleNamespace(status="active", last_modified_on=None)
        session = AsyncMock()
        session.get.return_value = conversation

        updated = await update_conversation_status(
            session=session,
            conversation_id=CONVERSATION_ID,
            status="Failed",
            audit_user_id=USER_ID,
        )

        assert updated is True
        assert conversation.status == "Failed"
        assert conversation.last_modified_by_user_id == USER_ID
        session.get.reset_mock()
        session.get.return_value = SimpleNamespace(status="Completed")

        updated = await update_conversation_status(
            session=session,
            conversation_id=CONVERSATION_ID,
            status="Failed",
            audit_user_id=USER_ID,
        )

        assert updated is False
        assert session.get.return_value.status == "Completed"

    asyncio.run(run())


def test_new_conversation_uses_supplied_channel():
    async def run() -> None:
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.add = MagicMock()
        session.execute.return_value = result

        await ensure_conversation(
            session=session,
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            conversation_id=CONVERSATION_ID,
            flow_version_id=FLOW_VERSION_ID,
            channel="voice",
            audit_user_id=USER_ID,
        )

        created = session.add.call_args.args[0]
        assert isinstance(created, Conversation)
        assert created.id == UUID(CONVERSATION_ID)
        assert created.channel == "voice"
        assert created.flow_version_id == UUID(FLOW_VERSION_ID)

    asyncio.run(run())
