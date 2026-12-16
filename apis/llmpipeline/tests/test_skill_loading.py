"""Regression tests for platform skill loading, companions, and tenant isolation.

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_skill_loading.py -q
"""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.features.langgraph.schemas.skill_schema import SkillConfig
from app.features.langgraph.skills import skill_loader
from app.features.langgraph.skills.skill_loader import (
    build_skill_prompt,
    expand_required_skill_names,
    load_platform_skills,
    resolve_skill_configs,
)
from app.features.langgraph.skills.skill_registry import (
    MAX_VISIBLE_SKILL_KEYS,
    SkillRegistry,
)


UI_SKILLS = [
    "ui-design-system",
    "ui-page-archetypes",
    "ui-data-viz",
    "ui-visual-review",
    "ui-a11y-review",
]


def _platform_registry() -> SkillRegistry:
    registry = SkillRegistry()
    load_platform_skills(registry, UI_SKILLS)
    return registry


def test_archetypes_pull_in_design_system_and_a11y():
    names = expand_required_skill_names(_platform_registry(), ["ui-page-archetypes"])
    assert names == ["ui-page-archetypes", "ui-design-system", "ui-a11y-review"]


def test_expansion_keeps_order_without_duplicates():
    names = expand_required_skill_names(
        _platform_registry(),
        ["ui-design-system", "ui-data-viz", "ui-page-archetypes"],
    )
    assert names == [
        "ui-design-system",
        "ui-data-viz",
        "ui-page-archetypes",
        "ui-a11y-review",
    ]


def test_unknown_skill_passes_through_unexpanded():
    assert expand_required_skill_names(_platform_registry(), ["missing"]) == ["missing"]


def test_design_system_description_covers_customer_facing_pages():
    skill = _platform_registry().get("ui-design-system")
    assert "internal business tools" not in skill.description
    assert "HTML page" in skill.description
    assert "customer-facing forms" in skill.description


def test_skill_prompt_injects_platform_skill_body():
    registry = _platform_registry()
    configs = resolve_skill_configs(registry, ["ui-design-system"])
    prompt = build_skill_prompt(configs)
    assert "--- SKILL.md ---" in prompt
    assert "## Self-contained HTML pages" in prompt


def test_skill_prompt_injects_body_after_checkpoint_round_trip():
    configs = resolve_skill_configs(_platform_registry(), ["ui-a11y-review"])
    as_state = [config.model_dump() for config in configs]
    for entry in as_state:
        entry["metadata"].pop("files", None)
    prompt = build_skill_prompt(as_state)
    assert "## Checklist" in prompt


def test_tenant_skill_is_invisible_to_other_tenants():
    registry = _platform_registry()
    override = SkillConfig(name="ui-design-system", description="tenant copy")
    registry.replace_tenant_skills("tenant-a", [override])

    assert registry.get_for_tenant("ui-design-system", "tenant-a").description == "tenant copy"
    assert registry.get_for_tenant("ui-design-system", "tenant-b").description != "tenant copy"
    assert registry.get("ui-design-system").description != "tenant copy"


def test_reload_drops_skills_no_longer_active():
    registry = SkillRegistry()
    registry.replace_tenant_skills(
        "tenant-a", [SkillConfig(name="old", description="d")]
    )
    registry.replace_tenant_skills("tenant-a", [])
    assert registry.get_for_tenant("old", "tenant-a") is None


def _custom_skill(name: str, content: str) -> SimpleNamespace:
    tenant_id = uuid4()
    return SimpleNamespace(
        id=uuid4(),
        tenant_id=tenant_id,
        space_id=None,
        name=name,
        description="",
        is_active=True,
        is_disabled=False,
        is_tenant_wide_access=False,
        created_by_user_id=uuid4(),
        files=[
            SimpleNamespace(
                id=uuid4(),
                file_name="SKILL.md",
                file_type="Markdown",
                content=content,
            )
        ],
    )


def test_string_license_front_matter_builds_a_config():
    config = skill_loader._build_custom_skill_config(
        _custom_skill(
            "licensed",
            "---\nname: licensed\ndescription: d\nlicense: MIT\n---\nbody",
        )
    )

    assert config is not None
    assert config.name == "licensed"
    assert config.description == "d"
    assert config.license.name == "MIT"


def test_front_matter_scalar_lists_are_normalized():
    config = skill_loader._build_custom_skill_config(
        _custom_skill(
            "child",
            "---\nname: child\ndescription: d\ntags: ui\n"
            "providers: anthropic\nrequires: parent\n---\n",
        )
    )

    assert config is not None
    assert config.metadata["tags"] == ["ui"]
    assert config.metadata["providers"] == ["anthropic"]
    assert config.metadata["requires"] == ["parent"]


class _FakeScalarResult:
    def __init__(self, items):
        self._items = items

    def unique(self):
        return self

    def scalars(self):
        return self

    def all(self):
        return self._items


class _FakeSkillSession:
    def __init__(self, custom, library, shared=None):
        self._results = [
            _FakeScalarResult(custom),
            _FakeScalarResult(library),
        ]
        if shared is not None:
            self._results.append(_FakeScalarResult(shared))

    async def execute(self, _statement):
        return self._results.pop(0)


class _FailingSkillSession:
    async def execute(self, _statement):
        raise RuntimeError("database is down")


def test_a_failed_load_drops_the_previous_script_allowlist():
    registry = SkillRegistry()
    tenant_id, user_id, space_id = str(uuid4()), str(uuid4()), str(uuid4())
    registry.set_visible_skill_names(tenant_id, user_id, space_id, {"own"})

    with pytest.raises(RuntimeError):
        asyncio.run(
            skill_loader.load_custom_skills(
                registry,
                _FailingSkillSession(),
                tenant_id,
                env_type="dev",
                space_id=space_id,
                user_id=user_id,
            )
        )

    assert registry.get_visible_skill_names(tenant_id, user_id, space_id) == frozenset()


def test_script_allowlist_is_scoped_by_environment():
    registry = SkillRegistry()
    tenant_id, user_id, space_id = str(uuid4()), str(uuid4()), str(uuid4())

    registry.set_visible_skill_names(tenant_id, user_id, space_id, {"dev-only"}, "dev")
    registry.set_visible_skill_names(
        tenant_id, user_id, space_id, {"prod-only"}, "prod"
    )

    assert registry.get_visible_skill_names(
        tenant_id, user_id, space_id, "dev"
    ) == frozenset({"dev-only"})
    assert registry.get_visible_skill_names(
        tenant_id, user_id, space_id, "prod"
    ) == frozenset({"prod-only"})


def test_script_allowlist_is_bounded():
    registry = SkillRegistry()
    tenant_id = str(uuid4())

    for index in range(MAX_VISIBLE_SKILL_KEYS + 1):
        registry.set_visible_skill_names(tenant_id, str(index), "", {"own"})

    assert (
        registry.get_visible_skill_names(tenant_id, "0", "")
        == frozenset()
    )
    assert registry.get_visible_skill_names(tenant_id, "1", "") == frozenset({"own"})


def test_loader_keeps_a_library_skill_with_a_string_license():
    licensed = _custom_skill(
        "licensed",
        "---\nname: licensed\ndescription: d\nlicense: MIT\n---\nbody",
    )
    registry = SkillRegistry()

    loaded = asyncio.run(
        skill_loader.load_custom_skills(
            registry,
            _FakeSkillSession([], [licensed]),
            str(licensed.tenant_id),
            env_type="dev",
        )
    )

    assert [config.name for config in loaded] == ["licensed"]

    resolved = resolve_skill_configs(
        registry,
        ["licensed"],
        tenant_id=str(licensed.tenant_id),
        tenant_only=True,
    )
    assert [config.name for config in resolved] == ["licensed"]
    prompt = build_skill_prompt(resolved)
    assert prompt is not None
    assert "- licensed:" in prompt
    assert "body" in prompt


def test_loader_allows_script_runs_only_for_skills_the_person_may_use():
    user_id = uuid4()
    space_id = uuid4()
    own = _custom_skill("own", "instructions")
    own.created_by_user_id = user_id
    own.space_id = space_id
    central = _custom_skill("central", "instructions")
    central.created_by_user_id = user_id
    peer = _custom_skill("peer", "instructions")
    peer.space_id = space_id
    shared = _custom_skill("shared", "instructions")
    shared.space_id = space_id
    tenant_wide = _custom_skill("tenant-wide", "instructions")
    tenant_wide.is_tenant_wide_access = True
    tenant_wide.space_id = space_id
    other_space = _custom_skill("other-space", "instructions")
    other_space.created_by_user_id = user_id
    other_space.space_id = uuid4()
    library = _custom_skill("library", "instructions")
    registry = SkillRegistry()

    asyncio.run(
        skill_loader.load_custom_skills(
            registry,
            _FakeSkillSession(
                [own, central, peer, shared, tenant_wide, other_space],
                [library],
                [shared.id],
            ),
            str(own.tenant_id),
            env_type="dev",
            space_id=str(space_id),
            user_id=str(user_id),
        )
    )

    assert registry.get_visible_skill_names(
        str(own.tenant_id), str(user_id), str(space_id)
    ) == {"own", "shared", "tenant-wide", "library"}
    assert (
        registry.get_visible_skill_names(
            str(own.tenant_id), str(user_id), str(uuid4())
        )
        == frozenset()
    )


def test_runnable_script_is_listed_but_its_code_stays_out_of_the_prompt():
    skill = _custom_skill("builder", "---\nname: builder\ndescription: d\n---\ninstructions")
    skill.files.append(
        SimpleNamespace(
            id=uuid4(),
            file_name="report.py",
            file_type="Python",
            content="print('script body')",
            is_runnable=True,
            runnable_packages="openpyxl",
            runnable_timeout_seconds=90,
        )
    )

    config = skill_loader._build_custom_skill_config(skill)
    prompt = build_skill_prompt([config], scripts_runnable=True)

    assert "Runnable scripts for builder" in prompt
    assert "report.py (needs openpyxl; timeout 90s)" in prompt
    assert f"/workspace/{skill_loader.skill_sandbox_folder(config)}" in prompt
    assert "print('script body')" not in prompt


def test_runnable_script_text_stays_visible_when_the_turn_cannot_run_it():
    skill = _custom_skill("builder", "---\nname: builder\ndescription: d\n---\ninstructions")
    skill.files.append(
        SimpleNamespace(
            id=uuid4(),
            file_name="report.py",
            file_type="Python",
            content="print('script body')",
            is_runnable=True,
            runnable_packages="openpyxl",
            runnable_timeout_seconds=90,
        )
    )

    config = skill_loader._build_custom_skill_config(skill)
    prompt = build_skill_prompt([config])

    assert "Runnable scripts for builder" not in prompt
    assert "run_skill_script" not in prompt
    assert "print('script body')" in prompt


def test_sandbox_turn_hides_an_unusable_runnable_script_from_the_prompt():
    skill = _custom_skill("builder", "---\nname: builder\ndescription: d\n---\ninstructions")
    skill.files.append(
        SimpleNamespace(
            id=uuid4(),
            file_name="report.py",
            file_type="Python",
            content="print('script body')",
            is_runnable=True,
            runnable_packages=None,
            runnable_timeout_seconds=None,
        )
    )

    config = skill_loader._build_custom_skill_config(skill)
    prompt = build_skill_prompt(
        [config],
        script_skill_names={"other"},
        hide_runnable_scripts=True,
    )

    assert "Runnable scripts for builder" not in prompt
    assert "/workspace/" not in prompt
    assert "print('script body')" not in prompt


def test_loader_skips_a_skill_that_fails_to_build(monkeypatch):
    good = _custom_skill("good", "")
    bad = _custom_skill("bad", "")

    def build(skill):
        if skill.name == "bad":
            raise ValueError("bad front-matter")
        return SkillConfig(name=skill.name, description="d")

    monkeypatch.setattr(skill_loader, "_build_custom_skill_config", build)
    registry = SkillRegistry()

    loaded = asyncio.run(
        skill_loader.load_custom_skills(
            registry,
            _FakeSkillSession([], [bad, good]),
            str(good.tenant_id),
            env_type="dev",
        )
    )

    assert [config.name for config in loaded] == ["good"]
    resolved = resolve_skill_configs(
        registry,
        ["good", "bad"],
        tenant_id=str(good.tenant_id),
        tenant_only=True,
    )
    assert [config.name for config in resolved] == ["good"]
