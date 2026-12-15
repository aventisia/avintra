"""A chat's user message is committed before the model runs; a voice turn commits it with the reply."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import HumanMessage

from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_providers_schemas import LLMRequest

USER = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None, user_id=None)


class ClientLeft(Exception):
    pass


def test_voice_user_message_is_not_committed_before_the_reply():
    db_session = MagicMock(commit=AsyncMock())
    commits_when_model_started: list[int] = []
    deleted_threads: list[str] = []

    class GraphCancelledBeforeFirstToken:
        async def astream_events(self, *_args, **_kwargs):
            commits_when_model_started.append(db_session.commit.await_count)
            raise ClientLeft
            yield

    async def delete_thread(thread_id: str) -> None:
        deleted_threads.append(thread_id)

    conversation_service = MagicMock(
        save_message=AsyncMock(),
        load_pending_handover=AsyncMock(return_value=None),
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=conversation_service)
    request = LLMRequest(
        provider="openai",
        model="gpt-test",
        input="hi",
        conversation_id="c1",
        action="AgentExecution",
        is_voice_agent=True,
        channel="voice",
        is_temp_chat=False,
    )

    async def run():
        async for _ in service._stream_normalized_impl(request, USER, db_session):
            pass

    with (
        patch.object(service, "_load_custom_tools", AsyncMock(return_value=set())),
        patch.object(service, "_load_custom_skills", AsyncMock()),
        patch.object(service, "_load_platform_tools", AsyncMock()),
        patch.object(service, "_graph", return_value=GraphCancelledBeforeFirstToken()),
        patch.object(service, "_clear_stale_approvals", AsyncMock(return_value=([], True))),
        patch.object(
            service,
            "_prepare_input",
            AsyncMock(return_value=([], [HumanMessage(content="hi")], set(), None)),
        ),
        patch(
            "app.features.langgraph.services.chat_service.graph_memory.adelete_thread",
            new=delete_thread,
        ),
        pytest.raises(ClientLeft),
    ):
        asyncio.run(run())

    conversation_service.save_message.assert_awaited_once()
    assert commits_when_model_started == [0]
    assert deleted_threads == ["c1"]


def test_user_message_is_committed_before_the_first_token():
    db_session = MagicMock(commit=AsyncMock())
    commits_when_model_started: list[int] = []

    class GraphCancelledBeforeFirstToken:
        async def astream_events(self, *_args, **_kwargs):
            commits_when_model_started.append(db_session.commit.await_count)
            raise ClientLeft
            yield

    conversation_service = MagicMock(save_message=AsyncMock())
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=conversation_service)
    request = LLMRequest(
        provider="openai",
        model="gpt-test",
        input="hi",
        conversation_id="c1",
        action="LandingChat",
        is_temp_chat=False,
    )

    async def run():
        async for _ in service._stream_normalized_impl(request, USER, db_session):
            pass

    with (
        patch.object(service, "_load_custom_tools", AsyncMock(return_value=set())),
        patch.object(service, "_load_custom_skills", AsyncMock()),
        patch.object(service, "_load_platform_tools", AsyncMock()),
        patch.object(service, "_graph", return_value=GraphCancelledBeforeFirstToken()),
        patch.object(service, "_clear_stale_approvals", AsyncMock(return_value=([], True))),
        patch.object(
            service,
            "_prepare_input",
            AsyncMock(return_value=([], [HumanMessage(content="hi")], set(), None)),
        ),
        pytest.raises(ClientLeft),
    ):
        asyncio.run(run())

    conversation_service.save_message.assert_awaited_once()
    assert commits_when_model_started == [1]


def test_resume_decisions_keeps_the_paused_conversation_checkpoint():
    deleted_threads: list[str] = []

    class GraphCancelledBeforeFirstToken:
        async def astream_events(self, *_args, **_kwargs):
            raise ClientLeft
            yield

    async def delete_thread(thread_id: str) -> None:
        deleted_threads.append(thread_id)

    service = ChatService(
        ToolRegistry(),
        SkillRegistry(),
        conversation_service=MagicMock(),
    )
    request = LLMRequest(
        provider="openai",
        model="gpt-test",
        input="hi",
        conversation_id="c1",
        action="AgentExecution",
        is_voice_agent=True,
        channel="voice",
        is_temp_chat=False,
    )

    async def run():
        async for _ in service._stream_normalized_impl(
            request,
            USER,
            db_session=MagicMock(),
            resume_decisions={"call-1": "approve"},
        ):
            pass

    with (
        patch.object(
            service,
            "_graph_for_conversation",
            return_value=GraphCancelledBeforeFirstToken(),
        ),
        patch(
            "app.features.langgraph.services.chat_service.graph_memory.adelete_thread",
            new=delete_thread,
        ),
        pytest.raises(ClientLeft),
    ):
        asyncio.run(run())

    assert deleted_threads == []
