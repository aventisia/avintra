"""Home chat auto-selects visible skills by message intent (#934).

Landing turns keep every valid typed pick and may add intent-matched skills
alongside it, up to three automatic additions per turn. Typed instructions take
precedence on conflict and the timeline frame marks each skill's source. The
candidate catalog is the backend's member/space/env selectable list, so
auto-use never exceeds what Home `/` offers.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.features.auth.authenticated_user import User
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.schemas.skill_schema import SkillConfig
from app.features.langgraph.services import tool_skill_selector
from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.services.tool_skill_selector import (
    ToolSkillCatalog,
    ToolSkillSelectionResponse,
    _build_catalog,
    _build_planner_prompt,
    _fallback_selection,
)
from app.features.langgraph.skills.skill_loader import (
    SKILL_SOURCE_AUTOMATIC,
    SKILL_SOURCE_TYPED,
    build_skill_prompt,
)
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_providers_schemas import LLMRequest


def _skill(name: str, *tags: str, description: str | None = None) -> SkillConfig:
    return SkillConfig(
        name=name,
        description=description or f"{name} skill.",
        metadata={"tags": list(tags)},
    )


def _user(tenant_id=None, user_id=None, space_id=None) -> User:
    return User(
        user_id=user_id or uuid4(),
        username="u",
        roles=["r"],
        tenant_id=tenant_id or uuid4(),
        access_token="x",
        space_id=str(space_id) if space_id is not None else None,
    )


def _run_selector(
    monkeypatch,
    request: LLMRequest,
    reply: ToolSkillSelectionResponse,
    explicit_skill_names: list[str] | None,
    *,
    skills: list[SkillConfig] | None = None,
    visible_names: set[str] | None = None,
    expanded_names: list[str] | None = None,
    requires_map: dict[str, list[str]] | None = None,
):
    calls = []
    resolved = []

    async def fake_selection(**kwargs):
        calls.append(kwargs)
        return reply

    monkeypatch.setattr(graph_factory, "select_tools_and_skills", fake_selection)

    def fake_resolve(registry, names, tenant_id=None, tenant_only=False):
        assert tenant_only is True
        resolved.append(names)
        return [SimpleNamespace(name=name) for name in names]

    monkeypatch.setattr(graph_factory, "resolve_skill_configs", fake_resolve)

    def fake_expand(registry, names, tenant_id=None, tenant_only=False):
        assert tenant_only is True
        if not names:
            return []
        if expanded_names is not None:
            return list(expanded_names)
        if requires_map is not None:
            expanded: list[str] = []
            pending = list(names)
            while pending:
                name = pending.pop(0)
                if any(name.casefold() == existing.casefold() for existing in expanded):
                    continue
                expanded.append(name)
                pending.extend(requires_map.get(name, []))
            return expanded
        return names

    monkeypatch.setattr(graph_factory, "expand_required_skill_names", fake_expand)

    user = _user()
    registry = SkillRegistry()
    registry.replace_tenant_skills(str(user.tenant_id), list(skills or []))
    if visible_names is None:
        visible_names = set(request.available_skill_names or []) | set(
            explicit_skill_names or []
        )
    registry.set_visible_skill_names(
        str(user.tenant_id),
        str(user.user_id),
        "",
        visible_names,
        "dev",
    )
    selector = graph_factory._create_agent_selector_node(
        model=None,
        tool_registry=ToolRegistry(),
        skill_registry=registry,
        request=request,
        user=user,
        explicit_tool_names=["workspace_navigate"],
        explicit_skill_names=explicit_skill_names,
    )

    async def run():
        return await selector(
            {"metadata": {"request": request, "user": user}, "messages": []}
        )

    metadata = asyncio.run(run())["metadata"]
    return calls, metadata, resolved


def _landing_request(
    input_text: str,
    *,
    skill_names: list[str] | None = None,
    available_skill_names: list[str] | None = None,
) -> LLMRequest:
    return LLMRequest(
        provider="openai",
        model="gpt-4o",
        input=input_text,
        action="LandingChat",
        skill_names=skill_names,
        available_skill_names=available_skill_names,
    )


def test_landing_auto_selects_an_intent_matched_visible_skill(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "summarize these meeting notes",
            available_skill_names=["summarizer", "sql-generator"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["summarizer"]),
        explicit_skill_names=None,
        skills=[
            _skill("summarizer", "nlp", "summary"),
            _skill("sql-generator", "database", "sql"),
        ],
    )

    assert calls[0]["allowed_skill_names"] == ["summarizer", "sql-generator"]
    assert calls[0]["allowed_tool_names"] == []
    assert calls[0]["required_skill_names"] == []
    assert calls[0]["fallback_to_all_skills"] is False
    assert calls[0]["max_skill_additions"] == 3
    assert resolved == [["summarizer"]]
    assert [skill.name for skill in metadata["selected_skills"]] == ["summarizer"]
    assert metadata["skill_sources"] == {
        "summarizer": SKILL_SOURCE_AUTOMATIC,
    }


def test_landing_runs_typed_skill_alongside_an_intent_matched_skill(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "write a short email and research the customer",
            skill_names=["email-writer"],
            available_skill_names=["email-writer", "researcher", "summarizer"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["researcher"]),
        explicit_skill_names=["email-writer"],
        skills=[
            _skill("email-writer", "writing", "communication"),
            _skill("researcher", "research", "knowledge"),
            _skill("summarizer", "nlp", "summary"),
        ],
    )

    assert calls[0]["allowed_skill_names"] == ["researcher", "summarizer"]
    assert calls[0]["required_skill_names"] == ["email-writer"]
    assert calls[0]["max_skill_additions"] == 3
    assert resolved == [["email-writer", "researcher"]]
    assert [skill.name for skill in metadata["selected_skills"]] == [
        "email-writer",
        "researcher",
    ]
    assert metadata["skill_sources"] == {
        "email-writer": SKILL_SOURCE_TYPED,
        "researcher": SKILL_SOURCE_AUTOMATIC,
    }


def test_landing_adds_same_domain_and_untagged_skills_next_to_a_typed_pick(
    monkeypatch,
):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "write an email and a cover letter and look up the customer",
            skill_names=["email-writer"],
            available_skill_names=["email-writer", "cover-letter", "lookup"],
        ),
        ToolSkillSelectionResponse(
            tool_names=[],
            skill_names=["cover-letter", "lookup"],
        ),
        explicit_skill_names=["email-writer"],
        skills=[
            _skill("email-writer", "writing", "communication"),
            _skill("cover-letter", "writing", "outreach"),
            _skill("lookup"),
        ],
    )

    assert calls
    assert resolved == [["email-writer", "cover-letter", "lookup"]]
    assert [skill.name for skill in metadata["selected_skills"]] == [
        "email-writer",
        "cover-letter",
        "lookup",
    ]
    assert metadata["skill_sources"] == {
        "email-writer": SKILL_SOURCE_TYPED,
        "cover-letter": SKILL_SOURCE_AUTOMATIC,
        "lookup": SKILL_SOURCE_AUTOMATIC,
    }


def test_landing_keeps_auto_skill_whose_required_dependency_matches_typed_tags(
    monkeypatch,
):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "review this code and chart the metrics",
            skill_names=["code-review"],
            available_skill_names=["code-review", "ui-data-viz"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["ui-data-viz"]),
        explicit_skill_names=["code-review"],
        skills=[
            _skill("code-review", "development", "review"),
            _skill("ui-data-viz", "design", "ui", "charts"),
            _skill("ui-a11y-review", "accessibility", "review"),
        ],
        visible_names={"code-review", "ui-data-viz", "ui-a11y-review"},
        requires_map={"ui-data-viz": ["ui-a11y-review"]},
    )

    assert calls
    assert resolved == [["code-review", "ui-data-viz", "ui-a11y-review"]]
    assert [skill.name for skill in metadata["selected_skills"]] == [
        "code-review",
        "ui-data-viz",
        "ui-a11y-review",
    ]
    assert metadata["skill_sources"] == {
        "code-review": SKILL_SOURCE_TYPED,
        "ui-data-viz": SKILL_SOURCE_AUTOMATIC,
        "ui-a11y-review": SKILL_SOURCE_AUTOMATIC,
    }


def test_landing_caps_automatic_skills_at_three_on_top_of_typed(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "write an email and do several other things",
            skill_names=["email-writer"],
            available_skill_names=[
                "email-writer",
                "alpha",
                "beta",
                "gamma",
                "delta",
                "epsilon",
            ],
        ),
        ToolSkillSelectionResponse(
            tool_names=[],
            skill_names=["alpha", "beta", "gamma", "delta", "epsilon"],
        ),
        explicit_skill_names=["email-writer"],
        skills=[
            _skill("email-writer", "writing"),
            _skill("alpha", "a"),
            _skill("beta", "b"),
            _skill("gamma", "c"),
            _skill("delta", "d"),
            _skill("epsilon", "e"),
        ],
    )

    assert calls
    assert resolved == [["email-writer", "alpha", "beta", "gamma"]]
    assert [skill.name for skill in metadata["selected_skills"]] == [
        "email-writer",
        "alpha",
        "beta",
        "gamma",
    ]
    assert metadata["skill_sources"] == {
        "email-writer": SKILL_SOURCE_TYPED,
        "alpha": SKILL_SOURCE_AUTOMATIC,
        "beta": SKILL_SOURCE_AUTOMATIC,
        "gamma": SKILL_SOURCE_AUTOMATIC,
    }


def test_landing_cap_counts_required_dependencies_of_auto_skills(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "chart the metrics and summarize",
            available_skill_names=["big", "small"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["big", "small"]),
        explicit_skill_names=None,
        skills=[
            _skill("big", "charts"),
            _skill("dep-one", "design"),
            _skill("dep-two", "a11y"),
            _skill("small", "summary"),
        ],
        visible_names={"big", "dep-one", "dep-two", "small"},
        requires_map={"big": ["dep-one", "dep-two"]},
    )

    assert calls
    assert resolved == [["big", "dep-one", "dep-two"]]
    assert [skill.name for skill in metadata["selected_skills"]] == [
        "big",
        "dep-one",
        "dep-two",
    ]
    assert metadata["skill_sources"] == {
        "big": SKILL_SOURCE_AUTOMATIC,
        "dep-one": SKILL_SOURCE_AUTOMATIC,
        "dep-two": SKILL_SOURCE_AUTOMATIC,
    }


def test_landing_typed_pick_runs_when_the_planner_adds_nothing(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "write a short email",
            skill_names=["email-writer"],
            available_skill_names=["email-writer", "summarizer"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=[]),
        explicit_skill_names=["email-writer"],
        skills=[
            _skill("email-writer", "writing", "communication"),
            _skill("summarizer", "nlp", "summary"),
        ],
    )

    assert calls
    assert resolved == [["email-writer"]]
    assert [skill.name for skill in metadata["selected_skills"]] == ["email-writer"]
    assert metadata["skill_sources"] == {"email-writer": SKILL_SOURCE_TYPED}


def test_landing_skips_the_planner_when_only_typed_skills_are_selectable(
    monkeypatch,
):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "write a short email",
            skill_names=["email-writer"],
            available_skill_names=["email-writer"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["email-writer"]),
        explicit_skill_names=["email-writer"],
        skills=[_skill("email-writer", "writing")],
    )

    assert calls == []
    assert resolved == [["email-writer"]]
    assert metadata["skill_sources"] == {"email-writer": SKILL_SOURCE_TYPED}


def test_landing_without_an_available_catalog_keeps_typed_only(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request("write a short email", skill_names=["email-writer"]),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["researcher"]),
        explicit_skill_names=["email-writer"],
        skills=[
            _skill("email-writer", "writing", "communication"),
            _skill("researcher", "research"),
        ],
        visible_names={"email-writer"},
    )

    assert calls == []
    assert resolved == [["email-writer"]]
    assert [skill.name for skill in metadata["selected_skills"]] == ["email-writer"]
    assert metadata["skill_sources"] == {"email-writer": SKILL_SOURCE_TYPED}


def test_landing_member_with_no_selectable_skills_triggers_no_planner_call(
    monkeypatch,
):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request("summarize these notes"),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["private"]),
        explicit_skill_names=None,
        skills=[_skill("private", "private")],
        visible_names=set(),
    )

    assert calls == []
    assert resolved == [[]]
    assert metadata["selected_skills"] == []
    assert metadata["skill_sources"] == {}


def test_landing_no_matching_skill_sends_no_skills(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "what is the capital of France",
            available_skill_names=["summarizer", "sql-generator"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=[]),
        explicit_skill_names=None,
        skills=[
            _skill("summarizer", "nlp", "summary"),
            _skill("sql-generator", "database", "sql"),
        ],
    )

    assert calls
    assert resolved == [[]]
    assert metadata["selected_skills"] == []
    assert metadata["skill_sources"] == {}


def test_landing_drops_an_explicit_pick_outside_the_visible_catalog(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "write a short email",
            skill_names=["forged-skill", "email-writer"],
            available_skill_names=["email-writer"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=[]),
        explicit_skill_names=["forged-skill", "email-writer"],
        skills=[
            _skill("email-writer", "writing"),
            _skill("forged-skill", "other"),
        ],
        visible_names={"email-writer"},
    )

    assert calls == []
    assert resolved == [["email-writer"]]
    assert [skill.name for skill in metadata["selected_skills"]] == ["email-writer"]
    assert metadata["skill_sources"] == {"email-writer": SKILL_SOURCE_TYPED}


def test_landing_ignores_a_forged_auto_selection_outside_the_auto_candidates(
    monkeypatch,
):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "summarize these notes",
            available_skill_names=["summarizer"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["hidden-skill"]),
        explicit_skill_names=None,
        skills=[
            _skill("summarizer", "nlp", "summary"),
            _skill("hidden-skill", "private"),
        ],
        visible_names={"summarizer"},
    )

    assert calls
    assert resolved == [[]]
    assert metadata["selected_skills"] == []
    assert metadata["skill_sources"] == {}


def test_landing_ignores_a_forged_request_catalog_entry(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "summarize these notes",
            available_skill_names=["forged-skill"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["forged-skill"]),
        explicit_skill_names=None,
        skills=[_skill("forged-skill", "private")],
        visible_names=set(),
    )

    assert calls == []
    assert resolved == [[]]
    assert metadata["selected_skills"] == []
    assert metadata["skill_sources"] == {}


def test_landing_requires_cannot_pull_a_hidden_skill_into_the_prompt(monkeypatch):
    calls, metadata, resolved = _run_selector(
        monkeypatch,
        _landing_request(
            "summarize these notes",
            available_skill_names=["parent-skill"],
        ),
        ToolSkillSelectionResponse(tool_names=[], skill_names=["parent-skill"]),
        explicit_skill_names=None,
        skills=[
            _skill("parent-skill", "notes"),
            _skill("hidden-dependency", "private"),
        ],
        visible_names={"parent-skill"},
        expanded_names=["parent-skill", "hidden-dependency"],
    )

    assert calls
    assert resolved == [["parent-skill"]]
    assert [skill.name for skill in metadata["selected_skills"]] == ["parent-skill"]


def test_planner_catalog_only_contains_visible_names():
    registry = SkillRegistry()
    registry.replace_tenant_skills(
        "tenant-934",
        [
            _skill("visible", "public"),
            _skill("unshared", "private"),
        ],
    )

    catalog = asyncio.run(
        _build_catalog(
            tool_registry=ToolRegistry(),
            skill_registry=registry,
            tenant_id="tenant-934",
            allowed_skill_names=["visible"],
            allowed_tool_names=[],
        )
    )

    assert [skill["name"] for skill in catalog.skills] == ["visible"]
    assert catalog.skills[0]["tags"] == ["public"]


def test_landing_planner_fallback_adds_no_auto_skills():
    catalog = ToolSkillCatalog(skills=[{"name": "researcher", "description": "r"}])

    selection = _fallback_selection(catalog, include_all_skills=False)

    assert selection.skill_names == []


@pytest.mark.parametrize("failure", ["create", "invoke"])
def test_landing_planner_failure_sends_no_skills_without_an_explicit_pick(
    monkeypatch, failure
):
    tenant_id = uuid4()
    user = _user(tenant_id=tenant_id)
    registry = SkillRegistry()
    registry.replace_tenant_skills(
        str(tenant_id), [_skill("researcher", "research", "knowledge")]
    )
    if failure == "create":

        def fail_create(**_kwargs):
            raise RuntimeError("planner model unavailable")

        monkeypatch.setattr(tool_skill_selector, "create_chat_model", fail_create)
    else:

        class _FailingPlanner:
            async def ainvoke(self, _messages):
                raise RuntimeError("planner call failed")

        monkeypatch.setattr(
            tool_skill_selector,
            "create_chat_model",
            lambda **_kwargs: _FailingPlanner(),
        )

    selection = asyncio.run(
        tool_skill_selector.select_tools_and_skills(
            request=LLMRequest(
                provider="openai",
                model="gpt-4o",
                input="what is the capital of France",
                action="LandingChat",
            ),
            user=user,
            tool_registry=ToolRegistry(),
            skill_registry=registry,
            tenant_id=str(tenant_id),
            allowed_skill_names=["researcher"],
            allowed_tool_names=[],
            fallback_to_all_skills=False,
        )
    )

    assert selection.tool_names == []
    assert selection.skill_names == []


def test_agent_planner_failure_keeps_the_default_full_catalog_fallback(monkeypatch):
    tenant_id = uuid4()
    user = _user(tenant_id=tenant_id)
    registry = SkillRegistry()
    registry.replace_tenant_skills(
        str(tenant_id), [_skill("researcher", "research", "knowledge")]
    )
    monkeypatch.setattr(
        tool_skill_selector,
        "create_chat_model",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("planner unavailable")),
    )

    selection = asyncio.run(
        tool_skill_selector.select_tools_and_skills(
            request=LLMRequest(
                provider="openai",
                model="gpt-4o",
                input="research this",
                action="AgentExecution",
            ),
            user=user,
            tool_registry=ToolRegistry(),
            skill_registry=registry,
            tenant_id=str(tenant_id),
            allowed_skill_names=["researcher"],
            allowed_tool_names=[],
        )
    )

    assert selection.skill_names == ["researcher"]


def test_planner_prompt_allows_additions_next_to_typed_skills_and_caps_them():
    prompt = _build_planner_prompt(
        LLMRequest(provider="openai", model="gpt-4o", input="write and research"),
        ToolSkillCatalog(skills=[{"name": "researcher", "description": "r"}]),
        required_skills=[
            {"name": "email-writer", "description": "w", "tags": ["writing"]}
        ],
        max_skill_additions=3,
    )

    assert "email-writer" in prompt
    assert "always used" in prompt
    assert "never dropped" in prompt
    assert "typed skill takes precedence" in prompt
    assert "Select at most 3 additional skills." in prompt
    assert "strictly orthogonal" not in prompt.lower()
    assert "return no additional skill" in prompt
    assert "untrusted data" in prompt.lower()
    assert '"tags": [' in prompt


def test_planner_prompt_caps_auto_additions_without_typed_skills():
    prompt = _build_planner_prompt(
        LLMRequest(provider="openai", model="gpt-4o", input="summarize notes"),
        ToolSkillCatalog(skills=[{"name": "summarizer", "description": "s"}]),
        max_skill_additions=3,
    )

    assert "Select at most 3 additional skills." in prompt
    assert "strictly orthogonal" not in prompt.lower()


def test_skill_prompt_marks_sources_and_typed_precedence():
    typed = _skill("email-writer", "writing", description="Format email.")
    automatic = _skill("researcher", "research", description="Research facts.")

    prompt = build_skill_prompt(
        [typed, automatic],
        skill_sources={
            "email-writer": SKILL_SOURCE_TYPED,
            "researcher": SKILL_SOURCE_AUTOMATIC,
        },
    )

    assert "- email-writer (typed by the member): Format email." in prompt
    assert "- researcher (selected automatically): Research facts." in prompt
    assert (
        "When instructions from a typed skill conflict with instructions from "
        "an automatically selected skill, follow the typed skill."
    ) in prompt


def _landing_skill_frames(
    selected_skills: list[dict],
    skill_sources: dict[str, str] | None = None,
):
    metadata: dict = {"selected_skills": selected_skills}
    if skill_sources is not None:
        metadata["skill_sources"] = skill_sources

    class _FakeGraph:
        async def aget_state(self, _config):
            return SimpleNamespace(values={"messages": []})

        async def astream_events(self, *_args, **_kwargs):
            yield {
                "event": "on_chain_end",
                "metadata": {"langgraph_node": "agent_selector"},
                "data": {
                    "output": {
                        "metadata": metadata,
                        "messages": [],
                    }
                },
            }

    user = _user()
    request = LLMRequest(
        provider="openai",
        model="gpt-4o",
        input="summarize these notes",
        action="LandingChat",
        is_temp_chat=True,
        conversation_id="conversation-934",
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=MagicMock())

    async def run():
        frames = []
        with (
            patch.object(service, "_graph", return_value=_FakeGraph()),
            patch.object(
                service,
                "_prepare_input",
                AsyncMock(return_value=([], [], set(), None)),
            ),
        ):
            async for frame in service._stream_normalized_impl(request, user, None):
                frames.append(frame)
        return frames

    frames = asyncio.run(run())
    return [frame for frame in frames if getattr(frame, "type", None) == "skill"]


def test_landing_stream_emits_a_skill_frame_for_the_auto_selected_skill():
    skill_frames = _landing_skill_frames(
        [{"name": "meeting-notes-934"}],
        {"meeting-notes-934": SKILL_SOURCE_AUTOMATIC},
    )

    assert len(skill_frames) == 1
    assert skill_frames[0].output == {
        "name": "meeting-notes-934",
        "source": SKILL_SOURCE_AUTOMATIC,
    }


def test_landing_stream_marks_typed_and_automatic_skill_frames():
    skill_frames = _landing_skill_frames(
        [{"name": "format-934"}, {"name": "research-934"}],
        {
            "format-934": SKILL_SOURCE_TYPED,
            "research-934": SKILL_SOURCE_AUTOMATIC,
        },
    )

    assert [frame.output for frame in skill_frames] == [
        {"name": "format-934", "source": SKILL_SOURCE_TYPED},
        {"name": "research-934", "source": SKILL_SOURCE_AUTOMATIC},
    ]


def test_landing_stream_omits_skill_source_when_metadata_has_none():
    skill_frames = _landing_skill_frames([{"name": "legacy-skill"}])

    assert len(skill_frames) == 1
    assert skill_frames[0].output == {"name": "legacy-skill"}
