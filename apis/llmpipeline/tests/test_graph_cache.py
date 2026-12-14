"""The compiled graph cache never serves one person's graph to another."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.services.conversation_service import ConversationService
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_providers_schemas import LLMRequest


def _user(tenant_id="tenant-1", user_id="user-1", space_id=None, env_type="dev"):
    return SimpleNamespace(
        access_token="jwt",
        tenant_id=tenant_id,
        user_id=user_id,
        space_id=space_id,
        env_type=env_type,
    )


def _request():
    return LLMRequest(
        provider="openai",
        model="gpt-5",
        input="hi",
        conversation_id="conversation-1",
    )


def test_the_graph_cache_is_scoped_to_the_person_and_space():
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    owner = _user()
    reader = _user(user_id="user-2")
    other_space = _user(space_id=str(uuid4()))
    other_env = _user(env_type="prod")

    with patch(
        "app.features.langgraph.services.chat_service.build_chat_graph",
        side_effect=lambda **kwargs: object(),
    ) as build:
        assert service._graph(_request(), owner) is service._graph(_request(), owner)
        assert service._graph(_request(), reader) is not service._graph(_request(), owner)
        assert service._graph(_request(), other_space) is not service._graph(_request(), owner)
        assert service._graph(_request(), other_env) is not service._graph(_request(), owner)

    assert build.call_count == 4


def test_the_turn_checks_the_supplied_conversation_owner():
    ensure = AsyncMock()
    service = ChatService(
        ToolRegistry(),
        SkillRegistry(),
        conversation_service=SimpleNamespace(ensure_conversation_access=ensure),
    )
    user = _user()
    db_session = MagicMock(spec=AsyncSession)

    asyncio.run(service._assert_conversation_owner(_request(), user, db_session))

    ensure.assert_awaited_once_with(db_session, "conversation-1", user)


def test_a_temp_chat_cannot_reuse_another_persons_conversation():
    service = ChatService(
        ToolRegistry(),
        SkillRegistry(),
        conversation_service=ConversationService(),
    )
    service.conversation_service.get_conversation_owner = AsyncMock(
        return_value=("another-tenant", "another-user")
    )
    request = _request()
    request.is_temp_chat = True

    with pytest.raises(PermissionError):
        asyncio.run(
            service._assert_conversation_owner(
                request, _user(), MagicMock(spec=AsyncSession)
            )
        )


def test_a_conversation_owned_by_another_person_is_refused():
    service = ConversationService()
    user = _user()
    service.get_conversation_owner = AsyncMock(
        return_value=(user.tenant_id, "another-user")
    )

    with pytest.raises(PermissionError):
        asyncio.run(
            service.ensure_conversation_access(
                object(), "conversation-1", user
            )
        )


def test_a_missing_conversation_is_the_first_turn_of_a_new_one():
    service = ConversationService()
    user = _user()
    service.get_conversation_owner = AsyncMock(return_value=None)

    asyncio.run(
        service.ensure_conversation_access(object(), "conversation-1", user)
    )
