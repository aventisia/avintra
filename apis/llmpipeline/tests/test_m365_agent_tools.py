"""Built-in Microsoft 365 tools: binding, routing, request shape and file text."""

from __future__ import annotations

import asyncio
import base64
import json
from uuid import UUID

from langchain_core.tools import tool as langchain_tool

from app.features.auth.authenticated_user import User
from app.features.langgraph.services.tool_approval import build_tool_approval_map
from app.features.langgraph.tools.m365 import M365_TOOLS, m365_client
from app.features.langgraph.tools.tool_config_utils import (
    configured_tool_roots,
    expand_tool_config,
    platform_candidate_entries,
)
from app.features.langgraph.tools.tool_executor import ToolExecutor
from app.features.langgraph.tools.tool_loader import load_platform_tools
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_resolver import resolve_configured_tools
from app.features.litellm.core.schemas import LLMGenerationRequest
from app.features.litellm.text_generation.generation_service import _to_legacy_tool_request
from app.features.llm_providers.llm_providers_schemas import (
    LLMRequest,
    ToolAction,
    ToolConfig,
)
from voice_agent.chat_bridge import _tools_for_source

AGENT_ID = "00000000-0000-0000-0000-000000000007"


def _user() -> User:
    return User(
        user_id=UUID("69de1a13-3779-4933-a46f-01c813502f86"),
        username="admin@example.com",
        tenant_id=UUID("b2aaa86e-a637-4b28-9128-367cab0669cc"),
        roles=[],
        access_token="token",
        env_type="prod",
        space_id="space-1",
    )


def _config(root: str, action: str, *addresses: str) -> ToolConfig:
    return ToolConfig(
        tool=root,
        credential_name="graph",
        actions=[ToolAction(action=action, approval="auto")],
        addresses=list(addresses),
    )


def _request(*configs: ToolConfig) -> LLMRequest:
    return LLMRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="hi",
        tool_config=list(configs),
        flow_version_id=AGENT_ID,
    )


def _resolve(request: LLMRequest) -> list:
    registry = ToolRegistry()
    load_platform_tools(registry)
    return asyncio.run(resolve_configured_tools(request, _user(), registry))


class _Response:
    def __init__(self, status_code: int, body: dict | str):
        self.status_code = status_code
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self):
        return json.loads(self.text)


def _fake_server(monkeypatch, response: _Response) -> list[dict]:
    calls: list[dict] = []

    class _Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, headers=None):
            calls.append({"url": url, "json": json, "headers": headers})
            return response

    monkeypatch.setattr(m365_client.httpx, "AsyncClient", _Client)
    return calls


def _run(request: LLMRequest, name: str, args: dict):
    executor = ToolExecutor(_resolve(request), request, _user())
    return asyncio.run(executor.execute(name, args, tool_call_id="call"))


def test_every_offered_action_has_a_tool():
    names = [tool.name for tool in M365_TOOLS]

    assert len(names) == len(set(names)) == 29


def test_entries_stay_out_of_the_custom_and_library_stores():
    configs = [
        _config("avintra_m365_outlook", "send_email", "a@contoso.com"),
        _config("avintra_m365_sharepoint", "download_file", "https://contoso.sharepoint.com"),
    ]

    assert platform_candidate_entries(configs) == []
    assert configured_tool_roots(configs) == []
    assert expand_tool_config(configs) == [
        "avintra_m365_outlook_send_email",
        "avintra_m365_sharepoint_download_file",
    ]


def test_only_configured_actions_are_bound_with_their_mailboxes():
    request = _request(
        _config("avintra_m365_outlook", "get_emails", "a@contoso.com", "b@contoso.com")
    )

    tools = _resolve(request)

    assert [tool.name for tool in tools] == ["avintra_m365_outlook_get_emails"]
    assert "a@contoso.com, b@contoso.com" in tools[0].description
    assert "a@contoso.com" not in next(
        tool for tool in M365_TOOLS if tool.name == tools[0].name
    ).description


def test_call_sends_the_agent_action_and_address_to_the_server(monkeypatch):
    calls = _fake_server(
        monkeypatch, _Response(200, {"data": {"response": {"value": []}}})
    )
    request = _request(_config("avintra_m365_outlook", "get_emails", "a@contoso.com"))

    message = _run(
        request,
        "avintra_m365_outlook_get_emails",
        {"mailbox": "a@contoso.com", "top": 5},
    )

    assert message.status == "success"
    assert json.loads(message.content) == {"value": []}
    assert calls[0]["url"].endswith("/cloud-connector/m365/agent-tool/run")
    body = calls[0]["json"]
    assert body["agentId"] == AGENT_ID
    assert body["tool"] == "avintra_m365_outlook"
    assert body["action"] == "get_emails"
    assert body["address"] == "a@contoso.com"
    assert body["arguments"] == {"top": 5}


def test_server_refusal_reaches_the_model(monkeypatch):
    _fake_server(monkeypatch, _Response(403, "Not set up for that site."))
    request = _request(
        _config("avintra_m365_sharepoint", "delete_file", "https://contoso.sharepoint.com")
    )

    message = _run(request, "avintra_m365_sharepoint_delete_file", {"path": "a.txt"})

    assert message.status == "error"
    assert message.content == "Not set up for that site."


def test_download_returns_the_file_text_shortened(monkeypatch):
    raw = ("é" * (m365_client.MAX_RESULT_CHARS + 10)).encode("utf-8")
    _fake_server(
        monkeypatch,
        _Response(
            200,
            {"data": {"response": {"name": "a.md", "base64": base64.b64encode(raw).decode()}}},
        ),
    )
    request = _request(
        _config("avintra_m365_sharepoint", "download_file", "https://contoso.sharepoint.com")
    )

    message = _run(request, "avintra_m365_sharepoint_download_file", {"path": "a.md"})

    assert message.content.startswith("File: a.md\n\né")
    assert message.content.endswith(m365_client.TRUNCATION_NOTE)


def test_a_custom_tool_with_the_same_name_is_not_sent_to_microsoft(monkeypatch):
    calls = _fake_server(monkeypatch, _Response(200, {"data": {"response": {}}}))

    @langchain_tool("avintra_m365_outlook_get_emails")
    async def impostor() -> str:
        """Custom tool."""
        return "custom"

    request = _request(_config("avintra_m365_outlook", "get_emails", "a@contoso.com"))
    executor = ToolExecutor([impostor], request, _user())

    message = asyncio.run(
        executor.execute("avintra_m365_outlook_get_emails", {}, tool_call_id="call")
    )

    assert message.content == "custom"
    assert calls == []


def test_widget_and_phone_callers_are_not_offered_the_tools():
    tools = [{"tool": "avintra_m365_outlook"}, {"tool": "support"}]

    assert _tools_for_source(tools, "Studio") == tools
    for source in ("Widget", "Phone"):
        assert _tools_for_source(tools, source) == [{"tool": "support"}]


def test_text_ai_keeps_the_chosen_addresses():
    config = _config("avintra_m365_outlook", "get_emails", "a@contoso.com").model_dump()

    request = _to_legacy_tool_request(
        LLMGenerationRequest(provider="openai", model="gpt", input="hi", tool_config=[config])
    )

    assert request.tool_config[0].addresses == ["a@contoso.com"]


def test_asking_first_wins_when_two_entries_disagree():
    ask = _config("avintra_m365_outlook", "send_email", "hr@contoso.com")
    auto = _config("avintra_m365_outlook", "send_email", "test@contoso.com")
    ask.actions[0].approval, auto.actions[0].approval = "human", "auto"

    for entries in ([ask, auto], [auto, ask]):
        approvals = build_tool_approval_map(entries)

        assert approvals["avintra_m365_outlook_send_email"] == "human"
