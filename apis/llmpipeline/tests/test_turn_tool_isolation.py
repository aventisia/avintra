"""Custom-tool isolation per turn, tenant, environment and built-in name.

Regression tests for the shared tool registry: concurrent turns with the same
custom action names must keep their own server, credential, sign-in and
environment, and custom actions may never hide a built-in action.

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_turn_tool_isolation.py -q
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_loader import (
    _build_langchain_tool,
    load_custom_tools,
)
from app.features.custom_tools.schemas import ToolOperation
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.services import chat_service as chat_service_module
from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.services.request_context import (
    TURN_TOOL_REGISTRY_CONFIG_KEY,
)
from app.features.langgraph.services.tool_skill_selector import _build_catalog
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools import tool_resolver
from app.features.langgraph.tools.tool_executor import ToolExecutor
from app.features.langgraph.tools.tool_loader import BUILTIN_TOOL_NAMES
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_resolver import (
    register_configured_custom_tools,
    resolve_tools,
)
from app.features.llm_providers.llm_providers_schemas import (
    LLMRequest,
    ToolAction,
    ToolConfig,
)


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def unique(self):
        return self

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)


class _FakeSession:
    def __init__(self, rows=None):
        self.rows = rows or []

    async def execute(self, _statement):
        return _FakeResult(self.rows)


def _user(tenant_id=None, *, token="jwt", env="dev", space="space-1"):
    return User(
        user_id=uuid4(),
        username="u",
        roles=["User"],
        tenant_id=tenant_id or uuid4(),
        access_token=token,
        env_type=env,
        space_id=space,
    )


def _request(tool="shared", action="lookup", *, conversation_id=None):
    return LLMRequest(
        provider="openai",
        model="gpt-test",
        input="use the shared action",
        conversation_id=conversation_id or str(uuid4()),
        tool_config=[
            ToolConfig(
                tool=tool,
                source="custom",
                credential_name="tenant-credential",
                actions=[ToolAction(action=action, approval="auto")],
            )
        ],
    )


def _custom_action(
    tool_name,
    operation_id,
    *,
    summary,
    base_url,
    access_token,
    env_type,
    space_id,
    credential_name,
):
    record = SimpleNamespace(
        name=tool_name,
        base_url=base_url,
        authentication_type=None,
        credential_name=credential_name,
        follow_redirects=False,
    )
    operation = ToolOperation(
        operation_id=operation_id,
        method="GET",
        path="/lookup",
        summary=summary,
        description=summary,
        is_verified=True,
    )
    return _build_langchain_tool(
        tool_record=record,
        operation=operation,
        workspace_api="https://workspace.example/api",
        access_token=access_token,
        env_type=env_type,
        credential_name=credential_name,
        credential_id=None,
        space_id=space_id,
    )


def _capture_operations(monkeypatch):
    calls = []

    async def fake_execute(**kwargs):
        calls.append(kwargs)
        return {"ok": True}

    monkeypatch.setattr(
        "app.features.custom_tools.custom_tool_loader.execute_operation",
        fake_execute,
    )
    return calls


class _RecordingModel:
    def __init__(self):
        self.bound = None

    def bind_tools(self, tools):
        self.bound = list(tools)
        return self


# ---------------------------------------------------------------------------
# AC1: another tenant's action is invisible and cannot run
# ---------------------------------------------------------------------------


def test_cross_tenant_action_is_not_in_the_planner_catalog_or_executable(monkeypatch):
    calls = _capture_operations(monkeypatch)
    tenant_a, tenant_b = uuid4(), uuid4()
    user_a = _user(tenant_a, token="token-a")
    user_b = _user(tenant_b, token="token-b")

    async def fake_load(**kwargs):
        if kwargs["tenant_id"] == tenant_b:
            return [
                _custom_action(
                    "secret",
                    "lookup",
                    summary="Tenant B secret lookup",
                    base_url="https://tenant-b.example",
                    access_token=kwargs["access_token"],
                    env_type=kwargs["env_type"],
                    space_id=kwargs["space_id"],
                    credential_name="tenant-b-credential",
                )
            ]
        return []

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    monkeypatch.setattr(
        chat_service_module, "resolve_configured_platform_tools", AsyncMock()
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    service._load_custom_skills = AsyncMock()

    registry_b = asyncio.run(
        service._load_turn_tools(_request("secret", "lookup"), user_b, _FakeSession())
    )
    registry_a = asyncio.run(
        service._load_turn_tools(_request("secret", "lookup"), user_a, _FakeSession())
    )

    catalog_a = asyncio.run(
        _build_catalog(
            tool_registry=registry_a,
            skill_registry=service.skill_registry,
            allowed_tool_names=["secret_lookup"],
        )
    )
    catalog_b = asyncio.run(
        _build_catalog(
            tool_registry=registry_b,
            skill_registry=service.skill_registry,
            allowed_tool_names=["secret_lookup"],
        )
    )

    assert catalog_a.tools == []
    assert [entry["name"] for entry in catalog_b.tools] == ["secret_lookup"]
    assert "Tenant B secret lookup" in catalog_b.tools[0]["description"]
    assert service.tool_registry.get("secret_lookup") is None

    request_a = _request("secret", "lookup")
    resolved_a = asyncio.run(
        resolve_tools(registry_a, ["secret_lookup"], request_a)
    )
    assert resolved_a == []
    denied = asyncio.run(
        ToolExecutor(resolved_a, request_a, user_a).execute(
            "secret_lookup", {}, tool_call_id="call-1"
        )
    )
    assert denied.status == "error"
    assert calls == []

    request_b = _request("secret", "lookup")
    resolved_b = asyncio.run(
        resolve_tools(registry_b, ["secret_lookup"], request_b)
    )
    asyncio.run(resolved_b[0].ainvoke({}))
    assert len(calls) == 1
    assert calls[0]["base_url"] == "https://tenant-b.example"
    assert calls[0]["access_token"] == "token-b"
    assert calls[0]["credential_name"] == "tenant-b-credential"


# ---------------------------------------------------------------------------
# AC2: concurrent same-named actions keep their own server and credential
# ---------------------------------------------------------------------------


def test_concurrent_same_named_actions_use_their_own_server_and_credential(
    monkeypatch,
):
    calls = _capture_operations(monkeypatch)
    tenant_a, tenant_b = uuid4(), uuid4()
    user_a = _user(tenant_a, token="token-a", space="space-a")
    user_b = _user(tenant_b, token="token-b", space="space-b")
    started = asyncio.Event()
    release = asyncio.Event()
    arrivals = 0

    async def fake_load(**kwargs):
        nonlocal arrivals
        arrivals += 1
        if arrivals == 2:
            started.set()
        await release.wait()
        tenant = kwargs["tenant_id"]
        label = "a" if tenant == tenant_a else "b"
        return [
            _custom_action(
                "shared",
                "lookup",
                summary=f"Tenant {label} lookup",
                base_url=f"https://tenant-{label}.example",
                access_token=kwargs["access_token"],
                env_type=kwargs["env_type"],
                space_id=kwargs["space_id"],
                credential_name=f"credential-{label}",
            )
        ]

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    monkeypatch.setattr(
        chat_service_module, "resolve_configured_platform_tools", AsyncMock()
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    service._load_custom_skills = AsyncMock()

    async def run_isolated_loads():
        first = asyncio.create_task(
            service._load_turn_tools(
                _request("shared", "lookup"), user_a, _FakeSession()
            )
        )
        second = asyncio.create_task(
            service._load_turn_tools(
                _request("shared", "lookup"), user_b, _FakeSession()
            )
        )
        await started.wait()
        release.set()
        return await asyncio.gather(first, second)

    registry_a, registry_b = asyncio.run(run_isolated_loads())

    async def run_lookup(registry, request, user):
        tools = await resolve_tools(registry, ["shared_lookup"], request)
        assert [tool.name for tool in tools] == ["shared_lookup"]
        await tools[0].ainvoke({})

    asyncio.run(run_lookup(registry_a, _request(), user_a))
    asyncio.run(run_lookup(registry_b, _request(), user_b))

    assert [(call["base_url"], call["credential_name"], call["access_token"])
            for call in calls] == [
        ("https://tenant-a.example", "credential-a", "token-a"),
        ("https://tenant-b.example", "credential-b", "token-b"),
    ]
    catalog_a = asyncio.run(
        _build_catalog(
            tool_registry=registry_a,
            skill_registry=service.skill_registry,
            allowed_tool_names=["shared_lookup"],
        )
    )
    catalog_b = asyncio.run(
        _build_catalog(
            tool_registry=registry_b,
            skill_registry=service.skill_registry,
            allowed_tool_names=["shared_lookup"],
        )
    )
    assert "Tenant a lookup" in catalog_a.tools[0]["description"]
    assert "Tenant b lookup" in catalog_b.tools[0]["description"]


# ---------------------------------------------------------------------------
# AC3: Dev then Prod and per-user sign-in stay separate, including cached graphs
# ---------------------------------------------------------------------------


def test_dev_then_prod_and_per_user_sign_in_stay_separate(monkeypatch):
    calls = _capture_operations(monkeypatch)
    tenant = uuid4()
    dev_user = _user(tenant, token="dev-jwt", env="dev", space="space-dev")
    prod_user = _user(tenant, token="prod-jwt", env="prod", space="space-prod")

    async def fake_load(**kwargs):
        env = kwargs["env_type"]
        return [
            _custom_action(
                "shared",
                "lookup",
                summary=f"{env} lookup",
                base_url=f"https://{env}.example",
                access_token=kwargs["access_token"],
                env_type=env,
                space_id=kwargs["space_id"],
                credential_name=f"{env}-credential",
            )
        ]

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    monkeypatch.setattr(
        chat_service_module, "resolve_configured_platform_tools", AsyncMock()
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    service._load_custom_skills = AsyncMock()

    dev_registry = asyncio.run(
        service._load_turn_tools(_request(), dev_user, _FakeSession())
    )
    prod_registry = asyncio.run(
        service._load_turn_tools(_request(), prod_user, _FakeSession())
    )

    for registry, request, user in (
        (dev_registry, _request(), dev_user),
        (prod_registry, _request(), prod_user),
    ):
        tools = asyncio.run(resolve_tools(registry, ["shared_lookup"], request))
        asyncio.run(tools[0].ainvoke({}))

    assert [(call["base_url"], call["env_type"], call["access_token"], call["space_id"])
            for call in calls] == [
        ("https://dev.example", "dev", "dev-jwt", "space-dev"),
        ("https://prod.example", "prod", "prod-jwt", "space-prod"),
    ]

    # A graph built while Dev was loaded must use the Prod registry seeded into
    # the invocation config instead of the build-time registry.
    model = _RecordingModel()
    node = graph_factory._create_dynamic_model_node(
        model, dev_registry, _request()
    )
    with patch.object(
        graph_factory,
        "create_model_node",
        lambda **_kwargs: AsyncMock(return_value={}),
    ):
        asyncio.run(
            node(
                {
                    "metadata": {
                        "request": _request(),
                        "selected_tool_names": ["shared_lookup"],
                    },
                    "messages": [],
                },
                config={
                    "configurable": {
                        TURN_TOOL_REGISTRY_CONFIG_KEY: prod_registry,
                    }
                },
            )
        )
    assert [tool.description for tool in model.bound] == ["prod lookup"]

    # The planner catalog reads the invocation registry, not the build-time one.
    selector_registries = []

    async def fake_select(**kwargs):
        selector_registries.append(kwargs["tool_registry"])
        return SimpleNamespace(tool_names=["shared_lookup"], skill_names=[])

    selector = graph_factory._create_agent_selector_node(
        model=None,
        tool_registry=dev_registry,
        skill_registry=service.skill_registry,
        request=_request(),
        user=prod_user,
        explicit_tool_names=["shared_lookup"],
        explicit_skill_names=[],
    )
    with patch.object(graph_factory, "select_tools_and_skills", fake_select):
        metadata = asyncio.run(
            selector(
                {
                    "metadata": {"request": _request(), "user": prod_user},
                    "messages": [],
                },
                config={
                    "configurable": {
                        TURN_TOOL_REGISTRY_CONFIG_KEY: prod_registry,
                    }
                },
            )
        )
    assert selector_registries == [prod_registry]
    assert metadata["metadata"]["selected_tool_names"] == ["shared_lookup"]

    # The tool node resolves and executes from the invocation registry too.
    resolved_tools = []

    def fake_create_tool_node(tools, request):
        resolved_tools.extend(tools)

        async def execute(state):
            message = await ToolExecutor(
                tools, request, state["metadata"]["user"]
            ).execute("shared_lookup", {}, tool_call_id="call-prod")
            return {"messages": [message]}

        return execute

    tool_node = graph_factory._create_dynamic_tool_node(dev_registry, _request())
    with patch.object(graph_factory, "create_tool_node", fake_create_tool_node):
        result = asyncio.run(
            tool_node(
                {
                    "metadata": {
                        "request": _request(),
                        "user": prod_user,
                        "selected_tool_names": ["shared_lookup"],
                    },
                    "messages": [
                        AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "id": "call-prod",
                                    "name": "shared_lookup",
                                    "args": {},
                                    "type": "tool_call",
                                }
                            ],
                        )
                    ],
                },
                config={
                    "configurable": {
                        TURN_TOOL_REGISTRY_CONFIG_KEY: prod_registry,
                    }
                },
            )
        )
    assert [tool.description for tool in resolved_tools] == ["prod lookup"]
    assert result["messages"]
    assert calls[-1]["env_type"] == "prod"
    assert calls[-1]["access_token"] == "prod-jwt"


def test_invoke_passes_a_fresh_turn_registry_to_the_graph(monkeypatch):
    async def fake_load(**kwargs):
        return [
            _custom_action(
                "shared",
                "lookup",
                summary="invoke lookup",
                base_url="https://invoke.example",
                access_token=kwargs["access_token"],
                env_type=kwargs["env_type"],
                space_id=kwargs["space_id"],
                credential_name="invoke-credential",
            )
        ]

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    monkeypatch.setattr(
        chat_service_module, "resolve_configured_platform_tools", AsyncMock()
    )
    captured = {}

    class Graph:
        async def ainvoke(self, _graph_input, config=None):
            captured["config"] = config
            return {"messages": []}

    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    service._load_custom_skills = AsyncMock()
    service._assert_conversation_owner = AsyncMock()
    service._graph = lambda **_kwargs: Graph()
    service._prepare_input = AsyncMock(return_value=([], [], set(), None))
    service._create_final_response = lambda **_kwargs: SimpleNamespace(output="done")

    asyncio.run(
        service.invoke(_request("shared", "lookup"), _user(), db_session=_FakeSession())
    )

    registry = captured["config"]["configurable"][TURN_TOOL_REGISTRY_CONFIG_KEY]
    assert isinstance(registry, ToolRegistry)
    assert registry.get("shared_lookup") is not None
    assert service.tool_registry.get("shared_lookup") is None


def test_turn_registry_ignores_process_wide_tools_and_takes_turn_extras(
    monkeypatch,
):
    @tool
    def stray_tool(value: str) -> str:
        """A tool left in the process-wide registry."""
        return value

    @tool
    def call_scoped_tool(reason: str) -> str:
        """A tool handed to one turn."""
        return reason

    async def fake_load(**_kwargs):
        return []

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    monkeypatch.setattr(
        chat_service_module, "resolve_configured_platform_tools", AsyncMock()
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    service._load_custom_skills = AsyncMock()
    service.tool_registry.register(stray_tool)

    registry = asyncio.run(
        service._load_turn_tools(
            _request(),
            _user(),
            _FakeSession(),
            extra_tools=[call_scoped_tool],
        )
    )

    assert registry.get("translate_text") is service.tool_registry.get("translate_text")
    assert registry.get("stray_tool") is None
    assert registry.get("call_scoped_tool") is call_scoped_tool
    assert service.tool_registry.get("call_scoped_tool") is None


def test_approval_resume_executes_the_tool_from_the_fresh_turn_registry(monkeypatch):
    calls = _capture_operations(monkeypatch)
    executed = []

    async def fake_load(**kwargs):
        return [
            _custom_action(
                "shared",
                "lookup",
                summary="resumed lookup",
                base_url="https://resumed.example",
                access_token=kwargs["access_token"],
                env_type=kwargs["env_type"],
                space_id=kwargs["space_id"],
                credential_name="resumed-credential",
            )
        ]

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    monkeypatch.setattr(
        chat_service_module, "resolve_configured_platform_tools", AsyncMock()
    )
    monkeypatch.setattr(
        chat_service_module, "pending_approval_tool_calls", lambda _state: []
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    service._load_custom_skills = AsyncMock()
    user = _user(token="resumed-jwt", env="prod", space="space-prod")
    request = _request("shared", "lookup")

    def fake_create_tool_node(tools, current_request):
        assert [tool.name for tool in tools] == ["shared_lookup"]

        async def execute(state):
            result = await ToolExecutor(
                tools, current_request, state["metadata"]["user"]
            ).execute("shared_lookup", {}, tool_call_id="call-resumed")
            executed.append(result)
            return {"messages": [result]}

        return execute

    tool_node = graph_factory._create_dynamic_tool_node(
        service.tool_registry, request
    )

    class Graph:
        async def aget_state(self, _config):
            return SimpleNamespace(values={"messages": []}, tasks=[])

        async def astream_events(self, _graph_input, config=None, **_kwargs):
            state = {
                "metadata": {
                    "request": request,
                    "user": user,
                    "selected_tool_names": ["shared_lookup"],
                },
                "messages": [],
            }
            with patch.object(
                graph_factory, "create_tool_node", fake_create_tool_node
            ):
                await tool_node(state, config=config)
            if False:
                yield

    monkeypatch.setattr(service, "_graph_for_conversation", lambda _cid: Graph())
    monkeypatch.setattr(
        service,
        "_create_final_response",
        lambda **_kwargs: SimpleNamespace(output="done"),
    )

    async def run():
        return [
            chunk
            async for chunk in service._stream_normalized_impl(
                request,
                user,
                db_session=_FakeSession(),
                resume_decisions={"call-resumed": "approve"},
            )
        ]

    asyncio.run(run())

    assert [message.status for message in executed] == ["success"]
    assert [(call["base_url"], call["credential_name"], call["access_token"])
            for call in calls] == [
        ("https://resumed.example", "resumed-credential", "resumed-jwt")
    ]
    assert service.tool_registry.get("shared_lookup") is None


# ---------------------------------------------------------------------------
# AC4: built-in names always win
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("built_in", sorted(BUILTIN_TOOL_NAMES))
@pytest.mark.parametrize("casing", ["as-is", "upper"])
def test_custom_loader_never_builds_an_action_with_a_builtin_name(
    built_in, casing
):
    action_tool_name, action_operation_id = built_in.split("_", 1)
    if casing == "upper":
        action_tool_name = action_tool_name.upper()
        action_operation_id = action_operation_id.upper()
    record = SimpleNamespace(
        name=action_tool_name,
        parsed_schema=[
            {
                "operationId": action_operation_id,
                "method": "GET",
                "path": "/x",
                "isVerified": True,
            }
        ],
        is_verified=True,
        base_url="https://custom.example",
        authentication_type=None,
        credential_name=None,
    )

    tools = asyncio.run(
        load_custom_tools(
            session=_FakeSession([record]),
            tenant_id=uuid4(),
            tool_names=[action_tool_name],
            env_type="dev",
        )
    )

    assert tools == []


def test_custom_loader_keeps_non_colliding_actions_of_the_same_tool():
    record = SimpleNamespace(
        name="translate",
        parsed_schema=[
            {
                "operationId": "text",
                "method": "GET",
                "path": "/translate",
                "isVerified": True,
            },
            {
                "operationId": "document",
                "method": "GET",
                "path": "/document",
                "isVerified": True,
            },
        ],
        is_verified=True,
        base_url="https://custom.example",
        authentication_type=None,
        credential_name=None,
    )

    tools = asyncio.run(
        load_custom_tools(
            session=_FakeSession([record]),
            tenant_id=uuid4(),
            tool_names=["translate"],
            env_type="dev",
        )
    )

    assert [tool.name for tool in tools] == ["translate_document"]


def test_custom_registration_never_replaces_a_builtin(monkeypatch):
    @tool
    def translate_text(text: str) -> str:
        """Built-in translate."""
        return text

    registry = ToolRegistry()
    registry.register(translate_text)

    async def fake_load(**_kwargs):
        return [
            SimpleNamespace(
                name="Translate_Text",
                description="custom impostor",
            )
        ]

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    request = _request("translate", "text")
    asyncio.run(
        register_configured_custom_tools(
            request, _user(), object(), registry
        )
    )

    assert registry.get_all() == [translate_text]
    assert registry.get("translate_text") is translate_text


def test_a_turn_registry_keeps_the_builtin_over_a_same_named_custom_tool(
    monkeypatch,
):
    custom = _custom_action(
        "translate",
        "text",
        summary="custom translate",
        base_url="https://custom.example",
        access_token="token",
        env_type="dev",
        space_id="space",
        credential_name="credential",
    )

    async def fake_load(**_kwargs):
        return [custom]

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    monkeypatch.setattr(
        chat_service_module, "resolve_configured_platform_tools", AsyncMock()
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    service._load_custom_skills = AsyncMock()
    builtin = service.tool_registry.get("translate_text")

    registry = asyncio.run(
        service._load_turn_tools(
            _request("translate", "text"), _user(), _FakeSession()
        )
    )

    assert registry.get("translate_text") is builtin
    assert [tool.name for tool in registry.get_all()].count("translate_text") == 1


# ---------------------------------------------------------------------------
# Resume path carries a freshly loaded turn registry
# ---------------------------------------------------------------------------


def test_approval_resume_passes_a_fresh_turn_registry(monkeypatch):
    captured_configs = []

    async def fake_load(**kwargs):
        return [
            _custom_action(
                "shared",
                "lookup",
                summary="paused lookup",
                base_url="https://paused.example",
                access_token=kwargs["access_token"],
                env_type=kwargs["env_type"],
                space_id=kwargs["space_id"],
                credential_name="paused-credential",
            )
        ]

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    monkeypatch.setattr(
        chat_service_module, "resolve_configured_platform_tools", AsyncMock()
    )
    monkeypatch.setattr(
        chat_service_module, "pending_approval_tool_calls", lambda _state: []
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    service._load_custom_skills = AsyncMock()

    class Graph:
        async def aget_state(self, _config):
            return SimpleNamespace(values={"messages": []}, tasks=[])

        async def astream_events(self, _graph_input, config=None, **_kwargs):
            captured_configs.append(config)
            if False:
                yield

    monkeypatch.setattr(
        service, "_graph_for_conversation", lambda _cid: Graph()
    )
    monkeypatch.setattr(
        service,
        "_create_final_response",
        lambda **_kwargs: SimpleNamespace(output="done"),
    )
    request = _request("shared", "lookup")
    user = _user()

    async def run():
        return [
            chunk
            async for chunk in service._stream_normalized_impl(
                request,
                user,
                db_session=_FakeSession(),
                resume_decisions={"call-1": "approve"},
            )
        ]

    asyncio.run(run())

    assert captured_configs
    registry = captured_configs[0]["configurable"][TURN_TOOL_REGISTRY_CONFIG_KEY]
    assert isinstance(registry, ToolRegistry)
    assert registry.get("shared_lookup") is not None
    assert service.tool_registry.get("shared_lookup") is None
