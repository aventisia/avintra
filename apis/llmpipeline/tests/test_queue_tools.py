"""Built-in Queues tool: configuration, headers, request shaping and routing."""

from __future__ import annotations

import asyncio
import base64
import json
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.features.auth.authenticated_user import User
from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.tools.queues import QUEUE_TOOLS, queues_client
from app.features.langgraph.tools.queues.queues_client import (
    QueueToolError,
    _build_request,
    _parse_filter,
    _work_item_data_text,
    execute_queue_tool_call,
    require_queue_tool_action,
)
from app.features.langgraph.tools.tool_config_utils import (
    configured_tool_roots,
    expand_tool_config,
    platform_candidate_entries,
)
from app.features.langgraph.tools.tool_executor import ToolExecutor
from app.features.langgraph.tools.tool_loader import load_platform_tools
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_resolver import resolve_configured_tools
from app.features.llm_providers.llm_providers_schemas import (
    LLMRequest,
    ToolAction,
    ToolConfig,
)
from langchain_core.tools import tool as langchain_tool
from voice_agent.chat_bridge import _tool_config

WORK_ITEM_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
AGENT_ID = str(UUID(int=7))


class _FakeResponse:
    def __init__(self, status_code: int = 200, payload=None):
        self.status_code = status_code
        if payload is None:
            self.content = b""
            self.text = ""
        else:
            raw = json.dumps(payload).encode("utf-8")
            self.content = raw
            self.text = raw.decode("utf-8")
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class _FakeAsyncClient:
    def __init__(self, responses, calls, **kwargs):
        self._responses = list(responses)
        self._calls = calls
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def request(self, method, path, json=None, headers=None):
        self._calls.append(
            {"method": method, "path": path, "json": json, "headers": headers}
        )
        return self._responses.pop(0)

    async def get(self, path, headers=None):
        self._calls.append(
            {"method": "GET", "path": path, "json": None, "headers": headers}
        )
        return self._responses.pop(0)


def _patch_client(monkeypatch, *responses):
    calls: list[dict] = []

    def factory(**kwargs):
        return _FakeAsyncClient(responses, calls, **kwargs)

    monkeypatch.setattr(queues_client.httpx, "AsyncClient", factory)
    return calls


def _user(**overrides) -> User:
    values = {
        "user_id": UUID("69de1a13-3779-4933-a46f-01c813502f86"),
        "username": "admin@example.com",
        "tenant_id": UUID("b2aaa86e-a637-4b28-9128-367cab0669cc"),
        "roles": [],
        "access_token": "jwt-token",
        "space_id": "space-1",
        "env_type": "prod",
        "queue_run_claim": "run-claim",
    }
    values.update(overrides)
    return User(**values)


def _decode_header(value: str):
    return json.loads(base64.b64decode(value).decode("utf-8"))


def _queue_config(
    *,
    tool: str = "avintra_queues",
    actions: list[str] | None = None,
    approvals: dict[str, str] | None = None,
) -> ToolConfig:
    approvals = approvals or {}
    return ToolConfig(
        tool=tool,
        actions=[
            ToolAction(action=action, approval=approvals.get(action, "auto"))
            for action in (actions or ["get_queue"])
        ],
    )


def test_require_queue_tool_action_accepts_only_configured_actions():
    config = _queue_config(actions=["get_queue"])

    require_queue_tool_action([config], "get_queue")
    for tool_config in ([config], []):
        with pytest.raises(QueueToolError, match="not configured"):
            require_queue_tool_action(tool_config, "delete_work_item")


def test_builtin_queues_skips_custom_and_platform_resolution():
    config = _queue_config(actions=["get_queue", "update_work_item"])

    assert platform_candidate_entries([config]) == []
    assert configured_tool_roots([config]) == []
    assert expand_tool_config([config]) == ["avintra_queues_get_queue", "avintra_queues_update_work_item"]

    registry = ToolRegistry()
    for tool in QUEUE_TOOLS:
        registry.register(tool)
    request = LLMRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="check the Sales queue",
        ref_type="Agent",
        ref_id=str(UUID(int=1)),
        ref_name="Support",
        action="AgentExecution",
        tool_config=[config],
    )
    resolved = asyncio.run(resolve_configured_tools(request, _user(), registry))

    assert [tool.name for tool in resolved] == ["avintra_queues_get_queue", "avintra_queues_update_work_item"]


def test_custom_tool_named_queues_stays_custom():
    config = ToolConfig(
        tool="queues",
        actions=[ToolAction(action="get_ticket", approval="auto")],
    )

    assert platform_candidate_entries([config]) == [config]
    assert configured_tool_roots([config]) == ["queues"]
    assert expand_tool_config([config]) == ["queues_get_ticket"]


def test_filter_parser_keeps_keywords_inside_names_and_values():
    conditions = _parse_filter("Priority = High AND Amount >= 1000")
    assert conditions == [
        {"field": "Priority", "comparisonOperator": "EqualTo", "value": "High"},
        {"field": "Amount", "comparisonOperator": "GreaterThanOrEqual", "value": "1000"},
    ]

    conditions = _parse_filter("Category = Support && Brand = Acme")
    assert [condition["field"] for condition in conditions] == ["Category", "Brand"]

    conditions = _parse_filter("Description = Research and Development")
    assert conditions == [
        {
            "field": "Description",
            "comparisonOperator": "EqualTo",
            "value": "Research and Development",
        }
    ]


@pytest.mark.parametrize(
    "expression",
    [
        "Priority = High OR Priority = Urgent",
        "Priority = High || Priority = Urgent",
        "Priority = High | Priority = Urgent",
    ],
)
def test_filter_parser_rejects_or(expression):
    with pytest.raises(QueueToolError, match="OR filters are not supported"):
        _parse_filter(expression)


def test_non_object_work_item_data_is_rejected():
    for value in ([1, 2], "[1, 2]"):
        for required in (True, False):
            with pytest.raises(QueueToolError, match="JSON object"):
                _work_item_data_text(value, required=required)


def test_create_work_item_sends_scope_headers(monkeypatch):
    calls = _patch_client(
        monkeypatch,
        _FakeResponse(200, {"data": {"id": WORK_ITEM_ID}, "message": "created"}),
    )

    result = asyncio.run(
        execute_queue_tool_call(
            "create_work_item",
            {
                "queue_name": "Sales",
                "work_item_data": {"title": "Follow up"},
                "description": "From chat",
            },
            _user(),
            AGENT_ID,
        )
    )

    assert result == '{"id": "0f8fad5b-d9cb-469f-a165-70867728950e"}'
    assert len(calls) == 1
    call = calls[0]
    assert call["method"] == "POST"
    assert call["path"] == "/workitem"
    assert call["json"] == {
        "queueName": "Sales",
        "workItemData": '{"title":"Follow up"}',
        "description": "From chat",
    }
    headers = call["headers"]
    assert headers["Authorization"] == "Bearer jwt-token"
    assert headers["X-Env-Type"] == "prod"
    assert headers["X-Space-Id"] == "space-1"
    assert headers["X-Queue-Run-Claim"] == "run-claim"
    assert headers["X-Queue-Tool-Agent"] == AGENT_ID
    assert _decode_header(headers["X-Queue-Tool-Actions"]) == ["create_work_item"]


def test_missing_queue_name_and_invalid_guid_fail_before_http(monkeypatch):
    calls = _patch_client(monkeypatch)

    with pytest.raises(QueueToolError, match="queue name is required"):
        asyncio.run(
            execute_queue_tool_call("get_work_items", {}, _user(), AGENT_ID)
        )

    with pytest.raises(QueueToolError, match="not a valid work item ID"):
        asyncio.run(
            execute_queue_tool_call(
                "route_work_item",
                {"work_item_id": "not-a-guid", "queue_name": "Sales"},
                _user(),
                AGENT_ID,
            )
        )

    assert calls == []


def test_update_work_item_resends_existing_details_and_only_supplied_fields(monkeypatch):
    calls = _patch_client(
        monkeypatch,
        _FakeResponse(
            200,
            {
                "data": {
                    "id": WORK_ITEM_ID,
                    "description": "Keep this description",
                    "isUserModified": True,
                    "workItemData": '{"title":"Should not be resent"}',
                }
            },
        ),
        _FakeResponse(200, {"data": {"id": WORK_ITEM_ID}, "message": "updated"}),
    )

    asyncio.run(
        execute_queue_tool_call(
            "update_work_item",
            {"work_item_id": WORK_ITEM_ID, "status": "Completed"},
            _user(),
            AGENT_ID,
        )
    )

    assert [call["method"] for call in calls] == ["GET", "PUT"]
    get_call, put_call = calls
    assert get_call["path"] == f"/workitem/{WORK_ITEM_ID}"
    assert get_call["headers"]["X-Queue-Tool-Agent"] == AGENT_ID
    assert _decode_header(get_call["headers"]["X-Queue-Tool-Actions"]) == [
        "update_work_item",
        "get_work_item_by_id",
    ]
    assert put_call["path"] == "/workitem"
    assert put_call["json"] == {
        "id": WORK_ITEM_ID,
        "isUserModified": True,
        "status": "Completed",
        "description": "Keep this description",
    }


def test_update_work_item_sends_supplied_description_and_data(monkeypatch):
    calls = _patch_client(
        monkeypatch,
        _FakeResponse(
            200,
            {
                "data": {
                    "id": WORK_ITEM_ID,
                    "description": "Old description",
                    "isUserModified": False,
                }
            },
        ),
        _FakeResponse(200, {"data": {"id": WORK_ITEM_ID}, "message": "updated"}),
    )

    asyncio.run(
        execute_queue_tool_call(
            "update_work_item",
            {
                "work_item_id": WORK_ITEM_ID,
                "description": "New description",
                "work_item_data": {"title": "Renamed"},
            },
            _user(),
            AGENT_ID,
        )
    )

    put_call = calls[1]
    assert put_call["json"] == {
        "id": WORK_ITEM_ID,
        "isUserModified": False,
        "workItemData": '{"title":"Renamed"}',
        "description": "New description",
    }


def test_build_request_maps_get_queue_path_and_escapes_name(monkeypatch):
    method, path, payload = asyncio.run(
        _build_request("get_queue", {"queue_name": "Sales / West"}, _user(), AGENT_ID)
    )

    assert method == "GET"
    assert path == "/by-name/Sales%20%2F%20West"
    assert payload is None


def test_executor_runs_configured_queue_action_only(monkeypatch):
    captured: list[tuple[str, str, dict]] = []

    async def fake_execute(action, args, user, agent_id):
        captured.append((action, agent_id, args))
        return "queue-result"

    monkeypatch.setattr(
        "app.features.langgraph.tools.tool_executor.execute_queue_tool_call",
        fake_execute,
    )
    request = LLMRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="check queue",
        ref_type="Agent",
        ref_id=str(UUID(int=1)),
        ref_name="Support",
        action="AgentExecution",
        tool_config=[_queue_config(actions=["get_queue"])],
    )
    get_queue = next(tool for tool in QUEUE_TOOLS if tool.name == "avintra_queues_get_queue")
    delete_item = next(tool for tool in QUEUE_TOOLS if tool.name == "avintra_queues_delete_work_item")

    allowed = asyncio.run(
        ToolExecutor([get_queue], request, _user()).execute(
            "avintra_queues_get_queue",
            {"queue_name": "Sales"},
            tool_call_id="call-1",
        )
    )
    assert allowed.status == "success"
    assert allowed.content == "queue-result"
    assert captured == [("get_queue", str(UUID(int=1)), {"queue_name": "Sales"})]

    rejected = asyncio.run(
        ToolExecutor([get_queue, delete_item], request, _user()).execute(
            "avintra_queues_delete_work_item",
            {"work_item_id": WORK_ITEM_ID},
            tool_call_id="call-2",
        )
    )
    assert rejected.status == "error"
    assert "not configured for this agent" in rejected.content
    assert len(captured) == 1


def test_custom_queues_action_is_not_routed_to_builtin_queues():
    @langchain_tool
    async def custom_queue_action() -> dict:
        """Custom queues-named action."""
        return {"ok": True}

    custom_queue_action.name = "avintra_queues_get_queue"
    request = LLMRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="check queue",
        ref_type="Agent",
        ref_id=str(UUID(int=2)),
        ref_name="Support",
        action="AgentExecution",
        tool_config=[
            ToolConfig(
                tool="queues",
                actions=[ToolAction(action="get_queue", approval="auto")],
            )
        ],
    )

    executor = ToolExecutor([custom_queue_action], request, _user())
    assert (
        asyncio.run(
            executor.try_connector("avintra_queues_get_queue", {}, tool_call_id="call-3")
        )
        is None
    )


def test_voice_tool_config_keeps_auto_queue_actions():
    configs = _tool_config(
        [
            {
                "tool": "avintra_queues",
                "actions": [
                    {"action": "get_queue", "approval": "auto"},
                    {"action": "delete_work_item", "approval": "human"},
                ],
            }
        ]
    )

    assert configs is not None
    assert len(configs) == 1
    assert configs[0].tool == "avintra_queues"
    assert configs[0].credential_name is None
    assert [action.action for action in configs[0].actions] == ["get_queue"]


def test_generation_service_forwards_flow_version():
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import (
        _to_legacy_tool_request,
    )

    request = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="check Sales",
        flow_version_id="flow-version-1",
        tool_config=[
            {
                "tool": "avintra_queues",
                "actions": [{"action": "get_queue", "approval": "auto"}],
            }
        ],
    )

    legacy = _to_legacy_tool_request(request)

    assert legacy.flow_version_id == "flow-version-1"
    assert legacy.tool_config is not None
    assert legacy.tool_config[0].tool == "avintra_queues"


def test_chat_turns_carry_the_queue_tools():
    platform = ToolRegistry()
    load_platform_tools(platform)

    turn = ChatService._new_turn_registry(SimpleNamespace(tool_registry=platform))

    assert {tool.name for tool in QUEUE_TOOLS} <= {tool.name for tool in turn.get_all()}
