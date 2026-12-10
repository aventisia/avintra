"""Voice pipeline turns skip the per-message tool/skill planner (#829 L3).

Like the realtime bridge, a voice turn binds every configured tool and skill;
chat turns still route through the planner.
"""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

from app.features.auth.authenticated_user import User
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.services.tool_skill_selector import (
    ToolSkillSelectionResponse,
)
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_providers_schemas import LLMRequest


def _request(input_text: str, *, voice: bool) -> LLMRequest:
    return LLMRequest(
        provider="openai",
        model="gpt-4o",
        input=input_text,
        is_voice_agent=voice,
        channel="voice" if voice else "chat",
    )


def _select(
    monkeypatch,
    request: LLMRequest,
    reply: ToolSkillSelectionResponse,
    skill_names: list[str] | None = None,
):
    calls = []

    async def fake_selection(**kwargs):
        calls.append(kwargs)
        return reply

    monkeypatch.setattr(graph_factory, "select_tools_and_skills", fake_selection)

    user = User(
        user_id=uuid4(),
        username="u",
        roles=["r"],
        tenant_id=uuid4(),
        access_token="x",
    )
    selector = graph_factory._create_agent_selector_node(
        model=None,
        tool_registry=ToolRegistry(),
        skill_registry=SkillRegistry(),
        request=request,
        user=user,
        explicit_tool_names=["email_send", "email_delete"],
        explicit_skill_names=skill_names,
    )

    async def run():
        return await selector(
            {"metadata": {"request": request, "user": user}, "messages": []}
        )

    return calls, asyncio.run(run())


def test_voice_turn_skips_the_planner_and_binds_every_configured_tool(monkeypatch):
    calls, result = _select(
        monkeypatch,
        _request("email the invoice", voice=True),
        ToolSkillSelectionResponse(tool_names=["email_send"], skill_names=[]),
    )

    assert calls == []
    assert result["metadata"]["selected_tool_names"] == ["email_send", "email_delete"]
    assert result["metadata"]["selected_skills"] == []


def test_voice_turn_binds_every_attached_skill(monkeypatch):
    resolved = []

    def fake_resolve(registry, names, tenant_id=None):
        resolved.append(names)
        return [SimpleNamespace(name=name) for name in names]

    monkeypatch.setattr(graph_factory, "resolve_skill_configs", fake_resolve)
    calls, result = _select(
        monkeypatch,
        _request("how are you?", voice=True),
        ToolSkillSelectionResponse(tool_names=[], skill_names=[]),
        skill_names=["billing-faq", "returns"],
    )

    assert calls == []
    assert resolved == [["billing-faq", "returns"]]
    assert [skill.name for skill in result["metadata"]["selected_skills"]] == [
        "billing-faq",
        "returns",
    ]


def test_chat_turn_still_uses_the_per_message_planner(monkeypatch):
    calls, result = _select(
        monkeypatch,
        _request("email the invoice", voice=False),
        ToolSkillSelectionResponse(tool_names=["email_send"], skill_names=[]),
    )

    assert calls
    assert result["metadata"]["selected_tool_names"] == ["email_send"]
