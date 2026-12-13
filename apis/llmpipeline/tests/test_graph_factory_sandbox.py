"""Home chat offers run_python, also when the turn picks a skill with /skill (#143)."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.features.auth.authenticated_user import User
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.sandbox import sandbox_tool_ee
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import RUN_PYTHON_TOOL_NAME
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.providers.anthropic_provider import HOME_CHAT_ACTION
from app.features.llm_providers.llm_providers_schemas import LLMRequest


def _select(monkeypatch, *, sandbox_enabled: bool, skill_names: list[str]):
    monkeypatch.setattr(sandbox_tool_ee.settings, "SANDBOX_ENABLED", sandbox_enabled)
    monkeypatch.setattr(sandbox_tool_ee, "is_community_deployment", lambda: False)
    monkeypatch.setattr(
        graph_factory,
        "resolve_skill_configs",
        lambda registry, names, tenant_id=None, tenant_only=False: [
            SimpleNamespace(name=name) for name in names
        ],
    )
    request = LLMRequest(
        provider="openai",
        model="gpt-4o",
        input="build a deck",
        action=HOME_CHAT_ACTION,
        channel="chat",
        conversation_id=str(uuid4()),
        skill_names=skill_names,
    )
    user = User(
        user_id=uuid4(), username="u", roles=["r"], tenant_id=uuid4(), access_token="x"
    )
    selector = graph_factory._create_agent_selector_node(
        model=None,
        tool_registry=ToolRegistry(),
        skill_registry=SkillRegistry(),
        request=request,
        user=user,
        explicit_tool_names=["workspace_navigate"],
        explicit_skill_names=["pptx"],
    )
    state = {"metadata": {"request": request, "user": user}, "messages": []}
    return asyncio.run(selector(state))["metadata"]


@pytest.mark.parametrize("skill_names", [[], ["pptx"]])
def test_home_chat_offers_run_python_with_or_without_a_picked_skill(
    monkeypatch, skill_names
):
    metadata = _select(monkeypatch, sandbox_enabled=True, skill_names=skill_names)

    assert RUN_PYTHON_TOOL_NAME in metadata["selected_tool_names"]
    assert "workspace_navigate" in metadata["selected_tool_names"]
    assert [skill.name for skill in metadata["selected_skills"]] == skill_names


def test_home_chat_does_not_offer_run_python_when_the_sandbox_is_off(monkeypatch):
    metadata = _select(monkeypatch, sandbox_enabled=False, skill_names=["pptx"])

    assert metadata["selected_tool_names"] == ["workspace_navigate"]
