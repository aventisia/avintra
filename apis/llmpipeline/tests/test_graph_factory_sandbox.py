"""Home chat offers run_python, also when the turn picks a skill with /skill (#143)."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.features.auth.authenticated_user import User
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.schemas.skill_schema import SkillConfig
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.sandbox import sandbox_tool_ee
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import RUN_PYTHON_TOOL_NAME
from app.features.langgraph.tools.sandbox.skill_script_tool_ee import (
    RUN_SKILL_SCRIPT_TOOL_NAME,
)
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.providers.anthropic_provider import HOME_CHAT_ACTION
from app.features.llm_providers.llm_providers_schemas import LLMRequest


def _select(
    monkeypatch,
    *,
    sandbox_enabled: bool,
    skill_names: list[str],
    skills=None,
    tool_names: list[str] | None = None,
    script_skill_names: set[str] | None = None,
    env_type: str = "dev",
):
    monkeypatch.setattr(sandbox_tool_ee.settings, "SANDBOX_ENABLED", sandbox_enabled)
    monkeypatch.setattr(sandbox_tool_ee, "is_community_deployment", lambda: False)
    monkeypatch.setattr(
        graph_factory,
        "resolve_skill_configs",
        lambda registry, names, tenant_id=None, tenant_only=False: (
            skills
            if skills is not None
            else [SimpleNamespace(name=name) for name in names]
        ),
    )
    skill_registry = SkillRegistry()
    allowed = (
        {name.casefold() for name in skill_names}
        if script_skill_names is None
        else {name.casefold() for name in script_skill_names}
    )
    monkeypatch.setattr(
        skill_registry,
        "get_visible_skill_names",
        lambda tenant_id, user_id, space_id="", env_type="": allowed,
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
        user_id=uuid4(),
        username="u",
        roles=["r"],
        tenant_id=uuid4(),
        access_token="x",
        env_type=env_type,
    )
    selector = graph_factory._create_agent_selector_node(
        model=None,
        tool_registry=ToolRegistry(),
        skill_registry=skill_registry,
        request=request,
        user=user,
        explicit_tool_names=tool_names or ["workspace_navigate"],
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


def _skill_with_script(*, is_runnable: bool, env_type: str | None = None) -> SkillConfig:
    metadata = {
        "files": [
            {
                "file_name": "build.py",
                "file_type": "Python",
                "content": "print('deck')",
                "is_runnable": is_runnable,
            }
        ]
    }
    if env_type is not None:
        metadata["env_type"] = env_type
    return SkillConfig(name="pptx", description="Builds decks", metadata=metadata)


def test_home_chat_offers_run_skill_script_for_a_selected_runnable_script(monkeypatch):
    metadata = _select(
        monkeypatch,
        sandbox_enabled=True,
        skill_names=["pptx"],
        skills=[_skill_with_script(is_runnable=True)],
    )

    assert RUN_SKILL_SCRIPT_TOOL_NAME in metadata["selected_tool_names"]


def test_a_skill_from_the_other_environment_never_offers_its_script(monkeypatch):
    metadata = _select(
        monkeypatch,
        sandbox_enabled=True,
        skill_names=["pptx"],
        skills=[_skill_with_script(is_runnable=True, env_type="dev")],
        env_type="prod",
    )

    assert metadata["selected_skills"] == []
    assert RUN_SKILL_SCRIPT_TOOL_NAME not in metadata["selected_tool_names"]


def test_home_chat_does_not_offer_run_skill_script_for_an_unusable_skill(
    monkeypatch,
):
    metadata = _select(
        monkeypatch,
        sandbox_enabled=True,
        skill_names=["pptx"],
        skills=[_skill_with_script(is_runnable=True)],
        script_skill_names={"other"},
    )

    assert RUN_SKILL_SCRIPT_TOOL_NAME not in metadata["selected_tool_names"]


def test_home_chat_does_not_offer_run_skill_script_without_a_runnable_script(
    monkeypatch,
):
    metadata = _select(
        monkeypatch,
        sandbox_enabled=True,
        skill_names=["pptx"],
        skills=[_skill_with_script(is_runnable=False)],
    )

    assert RUN_SKILL_SCRIPT_TOOL_NAME not in metadata["selected_tool_names"]


def test_run_skill_script_follows_the_run_python_sandbox_gate(monkeypatch):
    metadata = _select(
        monkeypatch,
        sandbox_enabled=False,
        skill_names=["pptx"],
        skills=[_skill_with_script(is_runnable=True)],
    )

    assert RUN_SKILL_SCRIPT_TOOL_NAME not in metadata["selected_tool_names"]


def test_a_configured_run_skill_script_is_dropped_without_a_runnable_script(
    monkeypatch,
):
    metadata = _select(
        monkeypatch,
        sandbox_enabled=True,
        skill_names=["pptx"],
        skills=[_skill_with_script(is_runnable=False)],
        tool_names=["workspace_navigate", RUN_SKILL_SCRIPT_TOOL_NAME],
    )

    assert RUN_SKILL_SCRIPT_TOOL_NAME not in metadata["selected_tool_names"]


def test_the_selector_reads_the_turn_user_not_the_cached_graph_user(monkeypatch):
    tenant_id, owner_id, reader_id, space_id = uuid4(), uuid4(), uuid4(), uuid4()
    owner = User(
        user_id=owner_id,
        username="owner",
        roles=["r"],
        tenant_id=tenant_id,
        access_token="owner-jwt",
        space_id=str(space_id),
    )
    reader = User(
        user_id=reader_id,
        username="reader",
        roles=["r"],
        tenant_id=tenant_id,
        access_token="reader-jwt",
        space_id=str(space_id),
    )
    request = LLMRequest(
        provider="openai",
        model="gpt-4o",
        input="build a deck",
        action=HOME_CHAT_ACTION,
        channel="chat",
        conversation_id=str(uuid4()),
        skill_names=[],
    )
    seen = {}
    skill_registry = SkillRegistry()
    monkeypatch.setattr(
        skill_registry,
        "get_visible_skill_names",
        lambda tenant, user, space="", env_type="": (
            seen.update(tenant=tenant, user=user, space=space, env=env_type)
            or frozenset()
        ),
    )
    monkeypatch.setattr(
        graph_factory,
        "resolve_skill_configs",
        lambda registry, names, tenant_id=None, tenant_only=False: [],
    )
    selector = graph_factory._create_agent_selector_node(
        model=None,
        tool_registry=ToolRegistry(),
        skill_registry=skill_registry,
        request=request,
        user=owner,
        explicit_tool_names=[],
        explicit_skill_names=[],
    )

    asyncio.run(
        selector(
            {
                "metadata": {"request": request, "user": reader},
                "messages": [],
            }
        )
    )

    assert seen == {
        "tenant": str(tenant_id),
        "user": str(reader_id),
        "space": str(space_id),
        "env": "dev",
    }
