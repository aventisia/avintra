"""Text AI tool loop, both text routes, and provider wiring."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool

from app.features.auth.authenticated_user import User
from app.features.langgraph.services import model_factory
from app.features.langgraph.services import (
    text_ai_finish_reason,
    text_ai_json_output,
    text_ai_messages,
)
from app.features.langgraph.services import text_ai_tool_runner as runner
from app.features.langgraph.services.text_ai_tool_runner import (
    MAX_TEXT_AI_TOOL_ROUNDS,
    TextAIToolResult,
    TextAIToolRunError,
    build_text_ai_messages,
    filter_auto_tool_config,
    run_text_ai_tools,
    supports_text_ai_tools,
)
from app.features.llm_providers.llm_providers_schemas import (
    LLMMessage,
    LLMRequest,
    ToolAction,
    ToolConfig,
)

TOOL_CONFIG = [
    ToolConfig(
        tool="outlook",
        credential_name="work-cred",
        actions=[ToolAction(action="send_email", approval="auto")],
    )
]


def _user() -> User:
    return User(
        user_id=UUID("69de1a13-3779-4933-a46f-01c813502f86"),
        username="admin@example.com",
        tenant_id=UUID("b2aaa86e-a637-4b28-9128-367cab0669cc"),
        roles=[],
        access_token="jwt-token",
        space_id="space-1",
    )


def _ai(
    content: str = "",
    tool_calls: list[dict] | None = None,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached: int = 0,
    cache_write: int = 0,
    reasoning: int = 0,
    finish_reason: str = "stop",
    response_metadata: dict | None = None,
) -> AIMessage:
    input_details = {"cache_read": cached}
    if cache_write:
        input_details["cache_creation"] = cache_write
    metadata = {"finish_reason": finish_reason}
    if response_metadata:
        metadata.update(response_metadata)
    return AIMessage(
        content=content,
        tool_calls=tool_calls or [],
        usage_metadata={
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "input_token_details": input_details,
            "output_token_details": {"reasoning": reasoning},
        },
        response_metadata=metadata,
    )


class _StructuredRunnable:
    def __init__(self, model: "_ScriptedModel"):
        self._model = model

    async def ainvoke(self, messages):
        self._model.structured_calls.append(list(messages))
        return self._model.structured_result


class _ScriptedModel:
    def __init__(self, responses, structured_result=None, structured_error=None):
        self._responses = list(responses)
        self.structured_result = structured_result
        self.structured_error = structured_error
        self.calls: list[list] = []
        self.bound_tools = None
        self.bindings: list[dict] = []
        self.structured_calls: list[list] = []
        self.structured_schema = None
        self.structured_kwargs = None

    def bind_tools(self, tools):
        self.bound_tools = list(tools)
        return self

    def bind(self, **kwargs):
        self.bindings.append(dict(kwargs))
        return self

    async def ainvoke(self, messages):
        self.calls.append(list(messages))
        if not self._responses:
            raise AssertionError("unexpected model call")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def with_structured_output(self, schema, **kwargs):
        if self.structured_error:
            raise self.structured_error
        self.structured_schema = schema
        self.structured_kwargs = kwargs
        return _StructuredRunnable(self)


@tool
def echo_tool(text: str) -> str:
    """Echo the supplied text."""
    return f"echo:{text}"


@tool
def exploding_tool(text: str) -> str:
    """Always fail."""
    raise RuntimeError("boom")


def _patch_runner(monkeypatch, model, tools=None, captured=None):
    captured = captured if captured is not None else {}

    def fake_create(llm_request, user, *, apply_reasoning_effort=False):
        captured["model_request"] = llm_request
        captured["apply_reasoning_effort"] = apply_reasoning_effort
        return model

    monkeypatch.setattr(runner, "create_chat_model", fake_create)
    monkeypatch.setattr(
        runner,
        "load_platform_tools",
        lambda registry: captured.update(loaded_registry=registry),
    )

    async def fake_resolve(request, user, registry, db_session=None):
        captured["resolved_request"] = request
        captured["resolved_session"] = db_session
        captured["resolved_registry"] = registry
        return list(tools or [])

    monkeypatch.setattr(runner, "resolve_configured_tools", fake_resolve)

    @asynccontextmanager
    async def fake_db(_name):
        yield "FAKE-SESSION"

    monkeypatch.setattr(runner, "get_db_session_context", fake_db)
    return captured


def _request(tool_config=None, **overrides) -> LLMRequest:
    values = {
        "provider": "openai",
        "model": "gpt-4o-mini",
        "input": "Do the thing",
        "action": "AgentExecution",
        "ref_type": "Agent",
        "ref_id": "agent-1",
        "ref_name": "Agent One",
        "tool_config": TOOL_CONFIG if tool_config is None else tool_config,
    }
    values.update(overrides)
    return LLMRequest(**values)


# ---------------------------------------------------------------------------
# Provider and action gating
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "provider", ["openai", "anthropic", "gemini", "googlegemini", "openrouter"]
)
def test_supported_text_ai_tool_providers(provider):
    assert supports_text_ai_tools(provider) is True


@pytest.mark.parametrize("provider", ["ollama", "deepinfra", "azure", "", None])
def test_unsupported_text_ai_tool_providers(provider):
    assert supports_text_ai_tools(provider) is False


def test_auto_only_filtering_drops_human_actions_and_empty_entries():
    configs = [
        ToolConfig(
            tool="outlook",
            credential_name="work-cred",
            actions=[
                ToolAction(action="send_email", approval="human"),
                ToolAction(action="read_email", approval="auto"),
            ],
        ),
        {"tool": "slack", "actions": [{"action": "chat.postMessage", "approval": "human"}]},
        {"tool": "github", "actions": [{"action": "issues.create", "approval": "auto"}]},
    ]

    filtered = filter_auto_tool_config(configs)

    assert [getattr(item, "tool", item.get("tool") if isinstance(item, dict) else None) for item in filtered] == [
        "outlook",
        "github",
    ]
    assert [(action.action, action.approval) for action in filtered[0].actions] == [
        ("read_email", "auto")
    ]
    assert len(configs[0].actions) == 2
    assert filtered[1]["actions"] == [{"action": "issues.create", "approval": "auto"}]


def test_runner_offers_and_executes_only_automatic_actions(monkeypatch):
    model = _ScriptedModel(
        [
            _ai(tool_calls=[{"name": "echo_tool", "args": {"text": "safe"}, "id": "c1"}]),
            _ai("done", finish_reason="stop"),
        ]
    )
    captured = _patch_runner(monkeypatch, model, tools=[echo_tool])
    request = _request(
        tool_config=[
            ToolConfig(
                tool="echo",
                credential_name="work-cred",
                actions=[
                    ToolAction(action="safe", approval="auto"),
                    ToolAction(action="dangerous", approval="human"),
                ],
            )
        ],
        max_output_tokens=0,
    )

    result = asyncio.run(run_text_ai_tools(request, _user()))

    assert captured["apply_reasoning_effort"] is True
    assert captured["model_request"].max_output_tokens is None
    assert captured["resolved_session"] == "FAKE-SESSION"
    resolved = captured["resolved_request"]
    assert [(action.action, action.approval) for action in resolved.tool_config[0].actions] == [
        ("safe", "auto")
    ]
    assert len(request.tool_config[0].actions) == 2
    assert result.output == "done"
    assert result.tools == [
        {
            "tool_call_id": "c1",
            "name": "echo_tool",
            "args": {"text": "safe"},
            "content": "echo:safe",
            "status": "success",
        }
    ]


def test_runner_does_not_offer_sandbox_tools_when_caller_spoofs_landing_chat(
    monkeypatch,
):
    from app.core.config import settings
    from app.features.langgraph.tools.tool_config_utils import expand_tool_config
    from app.features.langgraph.tools.tool_loader import load_platform_tools
    from app.features.langgraph.tools.tool_registry import ToolRegistry
    from app.features.langgraph.tools.tool_resolver import resolve_tools

    monkeypatch.setattr(settings, "SANDBOX_ENABLED", True)
    monkeypatch.setattr(settings, "ON_PREM_TENANT_ID", "tenant")
    monkeypatch.setattr(settings, "ON_PREM_INSTANCE_KEY", "key")
    request = _request(
        action="LandingChat",
        conversation_id="69de1a13-3779-4933-a46f-01c813502f86",
        is_temp_chat=False,
        channel="chat",
        tool_config=[
            ToolConfig(
                tool="run",
                actions=[ToolAction(action="python", approval="auto")],
            )
        ],
    )

    sanitized = runner._sanitized_request(request)

    assert sanitized.action == "AgentExecution"
    assert sanitized.conversation_id is None
    assert sanitized.is_temp_chat is False
    assert sanitized.channel == "chat"
    assert request.action == "LandingChat"
    registry = ToolRegistry()
    load_platform_tools(registry)
    resolved = asyncio.run(
        resolve_tools(
            registry,
            expand_tool_config(sanitized.tool_config),
            sanitized,
        )
    )
    assert resolved == []


def test_runner_resolves_custom_platform_and_corsair_tools_with_auto_actions(monkeypatch):
    from app.features.langgraph.tools import tool_resolver

    captured = {}
    custom_tool = SimpleNamespace(name="custom_echo")
    platform_tool = SimpleNamespace(name="platform_echo")
    corsair_tool = SimpleNamespace(name="slack.api.chat.postMessage")

    def fake_load_platform_tools(registry):
        registry.register(platform_tool)

    monkeypatch.setattr(runner, "load_platform_tools", fake_load_platform_tools)

    async def fake_register_custom(request, user, db, registry):
        captured["custom_request"] = request
        captured["custom_session"] = db
        registry.register(custom_tool)
        return {"custom_echo"}

    async def fake_resolve_platform(request, user, db, claimed):
        captured["platform_request"] = request
        captured["platform_session"] = db
        captured["claimed"] = claimed

    async def fake_corsair(names, llm_request):
        captured["corsair_names"] = names
        captured["corsair_request"] = llm_request
        return [corsair_tool]

    monkeypatch.setattr(
        tool_resolver, "register_configured_custom_tools", fake_register_custom
    )
    monkeypatch.setattr(
        tool_resolver, "resolve_configured_platform_tools", fake_resolve_platform
    )
    monkeypatch.setattr(
        tool_resolver, "_build_corsair_tools_for_names", fake_corsair
    )

    model = _ScriptedModel([_ai("ok")])
    _patch_runner(monkeypatch, model, tools=None)
    monkeypatch.setattr(runner, "load_platform_tools", fake_load_platform_tools)
    monkeypatch.setattr(runner, "resolve_configured_tools", tool_resolver.resolve_configured_tools)

    @asynccontextmanager
    async def fake_db(_name):
        yield "FAKE-SESSION"

    monkeypatch.setattr(runner, "get_db_session_context", fake_db)
    request = _request(
        tool_config=[
            ToolConfig(
                tool="custom",
                credential_name="work-cred",
                actions=[
                    ToolAction(action="echo", approval="auto"),
                    ToolAction(action="delete", approval="human"),
                ],
            ),
            ToolConfig(
                tool="platform",
                credential_name="work-cred",
                actions=[ToolAction(action="echo", approval="auto")],
            ),
            ToolConfig(
                tool="Slack",
                credential_name="work-cred",
                actions=[ToolAction(action="chat.postMessage", approval="auto")],
            ),
        ]
    )

    asyncio.run(run_text_ai_tools(request, _user()))

    assert captured["custom_session"] == "FAKE-SESSION"
    assert captured["platform_session"] == "FAKE-SESSION"
    assert captured["custom_request"].tool_config[0].actions == [
        ToolAction(action="echo", approval="auto")
    ]
    assert captured["platform_request"].tool_config[0].actions == [
        ToolAction(action="echo", approval="auto")
    ]
    assert captured["corsair_names"] == ["slack.api.chat.postMessage"]
    assert captured["corsair_request"].tool_config[2].actions == [
        ToolAction(action="chat.postMessage", approval="auto")
    ]
    assert [tool.name for tool in model.bound_tools] == [
        "custom_echo",
        "platform_echo",
        "slack.api.chat.postMessage",
    ]


# ---------------------------------------------------------------------------
# Loop behaviour
# ---------------------------------------------------------------------------


def test_multi_round_tools_are_fed_back_and_usage_is_summed(monkeypatch):
    model = _ScriptedModel(
        [
            _ai(
                tool_calls=[{"name": "echo_tool", "args": {"text": "one"}, "id": "c1"}],
                input_tokens=10,
                output_tokens=2,
                cached=3,
                reasoning=1,
                finish_reason="tool_calls",
            ),
            _ai(
                tool_calls=[{"name": "echo_tool", "args": {"text": "two"}, "id": "c2"}],
                input_tokens=20,
                output_tokens=4,
                finish_reason="tool_calls",
            ),
            _ai("final answer", input_tokens=30, output_tokens=5, finish_reason="stop"),
        ]
    )
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    result = asyncio.run(run_text_ai_tools(_request(), _user()))

    assert result.output == "final answer"
    assert result.finish_reason == "stop"
    assert result.status == "completed"
    assert result.input_tokens == 60
    assert result.output_tokens == 11
    assert result.input_cached_tokens == 3
    assert result.output_reasoning_tokens == 1
    assert [(item["tool_call_id"], item["content"], item["status"]) for item in result.tools] == [
        ("c1", "echo:one", "success"),
        ("c2", "echo:two", "success"),
    ]
    second_call_messages = model.calls[1]
    tool_messages = [m for m in second_call_messages if isinstance(m, ToolMessage)]
    assert [(m.tool_call_id, m.content) for m in tool_messages] == [("c1", "echo:one")]
    third_call_tool_messages = [m for m in model.calls[2] if isinstance(m, ToolMessage)]
    assert [m.tool_call_id for m in third_call_tool_messages] == ["c1", "c2"]


def test_tool_loop_stops_after_five_model_rounds(monkeypatch):
    model = _ScriptedModel(
        [
            _ai(
                f"thinking {index}",
                tool_calls=[
                    {"name": "echo_tool", "args": {"text": str(index)}, "id": f"c{index}"}
                ],
                finish_reason="tool_calls",
            )
            for index in range(MAX_TEXT_AI_TOOL_ROUNDS)
        ]
    )
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    result = asyncio.run(run_text_ai_tools(_request(), _user()))

    assert len(model.calls) == MAX_TEXT_AI_TOOL_ROUNDS
    assert len(result.tools) == MAX_TEXT_AI_TOOL_ROUNDS - 1
    assert result.output == "thinking 4"


def test_tool_loop_cap_with_empty_tool_call_answer_reports_incomplete(monkeypatch):
    model = _ScriptedModel(
        [
            _ai(
                "",
                tool_calls=[
                    {"name": "echo_tool", "args": {"text": str(index)}, "id": f"c{index}"}
                ],
                finish_reason="tool_calls",
            )
            for index in range(MAX_TEXT_AI_TOOL_ROUNDS)
        ]
    )
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    result = asyncio.run(run_text_ai_tools(_request(), _user()))

    assert len(model.calls) == MAX_TEXT_AI_TOOL_ROUNDS
    assert result.output == ""
    assert result.finish_reason == "tool_call"
    assert result.status == "incomplete"


def test_failing_tool_is_returned_to_the_model_and_listed(monkeypatch):
    model = _ScriptedModel(
        [
            _ai(
                tool_calls=[{"name": "exploding_tool", "args": {"text": "x"}, "id": "bad"}],
                finish_reason="tool_calls",
            ),
            _ai("The tool failed, sorry."),
        ]
    )
    _patch_runner(monkeypatch, model, tools=[exploding_tool])

    result = asyncio.run(run_text_ai_tools(_request(), _user()))

    assert result.output == "The tool failed, sorry."
    assert result.tools[0]["status"] == "error"
    assert result.tools[0]["tool_call_id"] == "bad"
    assert "boom" in result.tools[0]["content"]
    error_messages = [m for m in model.calls[1] if isinstance(m, ToolMessage)]
    assert error_messages and "boom" in str(error_messages[0].content)
    assert error_messages[0].status == "error"


def test_unconfigured_tool_call_is_returned_as_error_without_executing(monkeypatch):
    executed = []

    class FakeExecutor:
        def __init__(self, *args, **kwargs):
            pass

        async def execute(self, tool_name, args, *, tool_call_id):
            executed.append(tool_name)
            raise AssertionError("unconfigured tool must not execute")

    monkeypatch.setattr(runner, "ToolExecutor", FakeExecutor)
    model = _ScriptedModel(
        [
            _ai(
                tool_calls=[
                    {
                        "name": "slack.api.chat.postMessage",
                        "args": {"channel": "general"},
                        "id": "unbound",
                    }
                ],
                finish_reason="tool_calls",
            ),
            _ai("I cannot run that tool."),
        ]
    )
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    result = asyncio.run(run_text_ai_tools(_request(), _user()))

    assert executed == []
    assert result.output == "I cannot run that tool."
    assert result.tools == [
        {
            "tool_call_id": "unbound",
            "name": "slack.api.chat.postMessage",
            "args": {"channel": "general"},
            "content": "Tool 'slack.api.chat.postMessage' is not configured for this agent.",
            "status": "error",
        }
    ]
    error_messages = [m for m in model.calls[1] if isinstance(m, ToolMessage)]
    assert error_messages and "not configured" in error_messages[0].content


def test_anthropic_cache_tokens_are_split_and_accumulated(monkeypatch):
    input_details, cache_write = (
        {"cache_read": 3, "cache_creation": 4},
        4,
    )
    message = AIMessage(
        content="done",
        usage_metadata={
            "input_tokens": 10 + 3 + cache_write,
            "output_tokens": 5,
            "total_tokens": 10 + 3 + cache_write + 5,
            "input_token_details": input_details,
        },
        response_metadata={
            "finish_reason": "end_turn",
            "normalized_finish_reason": "stop",
        },
    )
    model = _ScriptedModel([message])
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    result = asyncio.run(
        run_text_ai_tools(_request(provider="anthropic"), _user())
    )

    assert result.input_tokens == 10
    assert result.input_cached_tokens == 3
    assert result.cache_write_tokens == 4
    assert result.output_tokens == 5
    assert result.finish_reason == "stop"
    assert result.status == "completed"


def test_anthropic_ephemeral_cache_creation_tokens_are_counted(monkeypatch):
    message = AIMessage(
        content="done",
        usage_metadata={
            "input_tokens": 17,
            "output_tokens": 5,
            "total_tokens": 22,
            "input_token_details": {
                "cache_read": 3,
                "cache_creation": 0,
                "ephemeral_5m_input_tokens": 4,
                "ephemeral_1h_input_tokens": 0,
            },
        },
        response_metadata={"finish_reason": "end_turn"},
    )
    model = _ScriptedModel([message])
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    result = asyncio.run(
        run_text_ai_tools(_request(provider="anthropic"), _user())
    )

    assert result.input_tokens == 10
    assert result.input_cached_tokens == 3
    assert result.cache_write_tokens == 4


def test_model_call_failure_propagates(monkeypatch):
    model = _ScriptedModel([RuntimeError("provider down")])
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    with pytest.raises(RuntimeError, match="provider down"):
        asyncio.run(run_text_ai_tools(_request(), _user()))


def test_model_call_failure_after_tool_round_preserves_partial_usage_and_tools(
    monkeypatch,
):
    model = _ScriptedModel(
        [
            _ai(
                tool_calls=[{"name": "echo_tool", "args": {"text": "hi"}, "id": "c1"}],
                input_tokens=7,
                output_tokens=2,
                cached=1,
                finish_reason="tool_calls",
            ),
            RuntimeError("provider down"),
        ]
    )
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    with pytest.raises(TextAIToolRunError) as exc_info:
        asyncio.run(run_text_ai_tools(_request(), _user()))

    assert isinstance(exc_info.value.cause, RuntimeError)
    partial = exc_info.value.partial_result
    assert partial.input_tokens == 7
    assert partial.input_cached_tokens == 1
    assert partial.output_tokens == 2
    assert partial.tools == [
        {
            "tool_call_id": "c1",
            "name": "echo_tool",
            "args": {"text": "hi"},
            "content": "echo:hi",
            "status": "success",
        }
    ]


def test_structured_output_is_applied_to_the_final_answer_with_tokens(monkeypatch):
    raw = _ai(
        '{"answer": "42"}',
        input_tokens=5,
        output_tokens=2,
        finish_reason="stop",
    )
    model = _ScriptedModel(
        [
            _ai(
                tool_calls=[{"name": "echo_tool", "args": {"text": "hi"}, "id": "c1"}],
                input_tokens=7,
                output_tokens=1,
                finish_reason="tool_calls",
            ),
            _ai("fallback text", input_tokens=3, output_tokens=1, finish_reason="stop"),
        ],
        structured_result={"raw": raw, "parsed": {"answer": "42"}, "parsing_error": None},
    )
    _patch_runner(monkeypatch, model, tools=[echo_tool])
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}}
    request = _request(is_json_output=True, json_schema=schema)

    result = asyncio.run(run_text_ai_tools(request, _user()))

    assert result.output == {"answer": "42"}
    assert result.finish_reason == "stop"
    assert result.input_tokens == 15
    assert result.output_tokens == 4
    assert result.tools[0]["content"] == "echo:hi"
    assert model.structured_schema == {
        "name": "StructuredResponse",
        "schema": {**schema, "title": "StructuredResponse"},
        "strict": False,
    }
    assert model.structured_kwargs == {
        "method": "json_schema",
        "strict": False,
        "include_raw": True,
    }
    assert any(isinstance(m, ToolMessage) for m in model.structured_calls[0])


@pytest.mark.parametrize("provider", ["anthropic", "googlegemini", "openrouter"])
def test_structured_output_uses_raw_schema_for_non_openai_providers(
    monkeypatch, provider
):
    raw = _ai('{"answer": "42"}', input_tokens=5, output_tokens=2)
    model = _ScriptedModel(
        [],
        structured_result={"raw": raw, "parsed": {"answer": "42"}, "parsing_error": None},
    )
    _patch_runner(monkeypatch, model, tools=[])
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}}
    request = _request(provider=provider, is_json_output=True, json_schema=schema)

    result = asyncio.run(run_text_ai_tools(request, _user()))

    assert result.output == {"answer": "42"}
    assert result.input_tokens == 5
    assert result.output_tokens == 2
    assert model.calls == []
    assert len(model.structured_calls) == 1
    assert model.structured_schema == {**schema, "title": "StructuredResponse"}
    assert model.structured_kwargs == {
        "method": "json_schema",
        "strict": True,
        "include_raw": True,
    }


@pytest.mark.parametrize(
    ("schema", "content", "expected_parsed"),
    [
        (
            {"type": "array", "items": {"type": "string"}},
            '["a", "b"]',
            ["a", "b"],
        ),
        (
            {"type": "object"},
            '{"answer": "42"}',
            {"answer": "42"},
        ),
        (
            {
                "anyOf": [
                    {"type": "object", "properties": {"answer": {"type": "string"}}},
                    {"type": "string"},
                ]
            },
            '{"answer": "42"}',
            {"answer": "42"},
        ),
        (
            {
                "type": "object",
                "properties": {
                    "answer": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["answer"],
            },
            '{"answer": "42"}',
            {"answer": "42"},
        ),
    ],
)
def test_structured_output_openai_preserves_raw_schema_and_optional_properties(
    schema, content, expected_parsed
):
    import json

    import httpx
    from langchain_core.messages import HumanMessage
    from langchain_openai import ChatOpenAI

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            model = ChatOpenAI(
                model="gpt-4o-mini",
                api_key="test-key",
                http_async_client=client,
            )
            full_schema = {**schema, "title": "StructuredResponse"}
            structured = text_ai_json_output.build_structured_model(model, "openai", full_schema)
            return await structured.ainvoke([HumanMessage(content="hi")])

    result = asyncio.run(run())

    full_schema = {**schema, "title": "StructuredResponse"}
    assert captured["body"]["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "StructuredResponse",
            "schema": full_schema,
            "strict": False,
        },
    }
    assert result["parsed"] == expected_parsed
    assert result["parsing_error"] is None


def test_structured_model_binding_failure_happens_before_tools_run(monkeypatch):
    executed = []

    class FailingExecutor:
        def __init__(self, *args, **kwargs):
            pass

        async def execute(self, *args, **kwargs):
            executed.append(True)
            raise AssertionError("tools must not execute")

    monkeypatch.setattr(runner, "ToolExecutor", FailingExecutor)
    model = _ScriptedModel([_ai("unused")], structured_error=ValueError("schema unsupported"))
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    with pytest.raises(ValueError, match="schema unsupported"):
        asyncio.run(
            run_text_ai_tools(
                _request(is_json_output=True, json_schema={"type": "object"}),
                _user(),
            )
        )

    assert model.calls == []
    assert executed == []


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "array", "items": 5},
        {"type": "notatype"},
        {"type": "object", "required": "name"},
    ],
)
def test_invalid_json_schema_structure_is_rejected_before_tools(monkeypatch, schema):
    model = _ScriptedModel([_ai("unused")])
    captured = _patch_runner(monkeypatch, model, tools=[echo_tool])

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
            run_text_ai_tools(
                _request(is_json_output=True, json_schema=schema), _user()
            )
        )

    assert exc_info.value.status_code == 400
    assert "not a valid JSON schema" in exc_info.value.detail
    assert model.calls == []
    assert "resolved_request" not in captured


def test_runner_offloads_model_and_message_construction_from_the_event_loop(
    monkeypatch,
):
    import threading

    model = _ScriptedModel([_ai("ok")])
    _patch_runner(monkeypatch, model, tools=[echo_tool])
    event_loop_thread = threading.get_ident()
    threads = {}

    def fake_create(llm_request, user, *, apply_reasoning_effort=False):
        threads["model"] = threading.get_ident()
        return model

    def fake_messages(request):
        threads["messages"] = threading.get_ident()
        return [HumanMessage(content="hi")]

    monkeypatch.setattr(runner, "create_chat_model", fake_create)
    monkeypatch.setattr(runner, "build_text_ai_messages", fake_messages)

    result = asyncio.run(run_text_ai_tools(_request(), _user()))

    assert result.output == "ok"
    assert threads["model"] != event_loop_thread
    assert threads["messages"] != event_loop_thread


def test_json_output_applies_after_tool_calls_and_parses_the_answer(monkeypatch):
    model = _ScriptedModel(
        [
            _ai(
                tool_calls=[{"name": "echo_tool", "args": {"text": "hi"}, "id": "c1"}],
                input_tokens=7,
                output_tokens=1,
                finish_reason="tool_calls",
            ),
            _ai('{"ok": true}', input_tokens=3, output_tokens=1, finish_reason="stop"),
        ]
    )
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    result = asyncio.run(run_text_ai_tools(_request(is_json_output=True), _user()))

    assert result.output == {"ok": True}
    assert result.input_tokens == 10
    assert result.output_tokens == 2
    assert result.tools[0]["content"] == "echo:hi"
    assert len(model.calls) == 2
    assert model.bindings == [
        {"extra_body": {"response_format": {"type": "json_object"}}}
    ]
    first_call_messages = model.calls[0]
    assert isinstance(first_call_messages[0], SystemMessage)
    assert "valid JSON" in first_call_messages[0].content
    final_call_messages = model.calls[1]
    assert any(isinstance(m, ToolMessage) for m in final_call_messages)


@pytest.mark.parametrize(
    ("provider", "has_tools", "expected_binding"),
    [
        (
            "openai",
            True,
            {"extra_body": {"response_format": {"type": "json_object"}}},
        ),
        ("openai", False, {"extra_body": {"response_format": {"type": "json_object"}}}),
        ("openrouter", True, {"response_format": {"type": "json_object"}}),
        ("openrouter", False, {"response_format": {"type": "json_object"}}),
        ("googlegemini", False, {"response_mime_type": "application/json"}),
        # Gemini rejects JSON mode together with function declarations.
        ("googlegemini", True, None),
        ("anthropic", True, None),
        ("anthropic", False, None),
    ],
)
def test_json_output_binds_provider_mode_or_prompt_instruction(
    monkeypatch, provider, has_tools, expected_binding
):
    model = _ScriptedModel([_ai('{"ok": true}')])
    _patch_runner(monkeypatch, model, tools=[echo_tool] if has_tools else [])

    result = asyncio.run(
        run_text_ai_tools(
            _request(provider=provider, is_json_output=True), _user()
        )
    )

    assert result.output == {"ok": True}
    assert len(model.calls) == 1
    assert any(
        isinstance(message, SystemMessage)
        and "Return your response in valid JSON format." in str(message.content)
        for message in model.calls[0]
    )
    if expected_binding is None:
        assert model.bindings == []
    else:
        assert model.bindings == [expected_binding]


def test_json_output_openai_tools_use_extra_body_and_send_provider_mode():
    import json

    import httpx
    from langchain_core.messages import HumanMessage
    from langchain_openai import ChatOpenAI

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": '{"ok": true}',
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    async def run():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        model = ChatOpenAI(
            model="gpt-4o-mini",
            api_key="test-key",
            http_async_client=client,
            extra_body={"reasoning_effort": "low"},
        )
        kwargs = text_ai_json_output._json_output_bind_kwargs(
            model, "openai", has_tools=True
        )
        bound = model.bind_tools([echo_tool]).bind(**kwargs)
        return await bound.ainvoke([HumanMessage(content="hi")])

    message = asyncio.run(run())

    assert message.content == '{"ok": true}'
    assert captured["body"]["response_format"] == {"type": "json_object"}
    assert captured["body"]["reasoning_effort"] == "low"
    assert [
        tool["function"]["name"] for tool in captured["body"]["tools"]
    ] == ["echo_tool"]


def test_json_output_openai_responses_api_uses_response_format():
    from langchain_core.messages import HumanMessage
    from langchain_openai import ChatOpenAI

    model = ChatOpenAI(model="gpt-5-pro", api_key="test-key")
    kwargs = text_ai_json_output._json_output_bind_kwargs(model, "openai", has_tools=True)

    assert kwargs == {"response_format": {"type": "json_object"}}
    payload = model._get_request_payload(
        [HumanMessage(content="hi")], **model.bind(**kwargs).kwargs
    )
    assert payload["text"]["format"] == {"type": "json_object"}
    assert "response_format" not in payload


def test_json_output_gemini_and_openrouter_payloads():
    from langchain_core.messages import HumanMessage
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_openrouter import ChatOpenRouter

    gemini_model = ChatGoogleGenerativeAI(
        model="gemini-2.5-flash", google_api_key="test-key"
    )
    gemini_kwargs = text_ai_json_output._json_output_bind_kwargs(
        gemini_model, "googlegemini", has_tools=False
    )
    gemini_request = gemini_model._prepare_request(
        [HumanMessage(content="hi")], **gemini_kwargs
    )
    assert gemini_request["config"].response_mime_type == "application/json"
    assert (
        text_ai_json_output._json_output_bind_kwargs(
            gemini_model, "googlegemini", has_tools=True
        )
        == {}
    )

    openrouter_model = ChatOpenRouter(
        model="openai/gpt-4o-mini",
        api_key="test-key",
        base_url="https://example.com/api/v1",
    )
    openrouter_kwargs = text_ai_json_output._json_output_bind_kwargs(
        openrouter_model, "openrouter", has_tools=True
    )
    _, params = openrouter_model._create_message_dicts(
        [HumanMessage(content="hi")], None
    )
    assert {**params, **openrouter_kwargs}["response_format"] == {
        "type": "json_object"
    }


def test_invalid_json_schema_is_rejected(monkeypatch):
    model = _ScriptedModel([_ai("unused")])
    captured = _patch_runner(monkeypatch, model, tools=[echo_tool])

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(run_text_ai_tools(_request(is_json_output=True, json_schema="{bad"), _user()))

    assert exc_info.value.status_code == 400
    assert model.calls == []
    assert "resolved_request" not in captured


@pytest.mark.parametrize("blank_schema", ["", "   ", {}, None])
def test_blank_json_schema_falls_back_to_json_mode(monkeypatch, blank_schema):
    model = _ScriptedModel([_ai('{"ok": true}')])
    _patch_runner(monkeypatch, model, tools=[echo_tool])

    result = asyncio.run(
        run_text_ai_tools(
            _request(is_json_output=True, json_schema=blank_schema), _user()
        )
    )

    assert result.output == {"ok": True}
    assert model.structured_schema is None
    assert len(model.calls) == 1
    assert model.bindings == [
        {"extra_body": {"response_format": {"type": "json_object"}}}
    ]
    assert result.tools == []
    assert any(
        isinstance(message, SystemMessage)
        and "valid JSON" in str(message.content)
        for message in model.calls[0]
    )


@pytest.mark.parametrize(
    ("metadata", "expected_reason", "expected_status"),
    [
        ({"finish_reason": "STOP"}, "stop", "completed"),
        ({"finish_reason": "MAX_TOKENS"}, "length", "incomplete"),
        ({"finish_reason": "SAFETY"}, "content_filter", "failed"),
        ({"finish_reason": "RECITATION"}, "content_filter", "failed"),
        ({"finish_reason": "MALFORMED_FUNCTION_CALL"}, "error", "failed"),
        ({"finish_reason": "OTHER"}, "error", "failed"),
        ({"finish_reason": "STOP", "normalized_finish_reason": "other"}, "stop", "completed"),
        (
            {
                "finish_reason": "end_turn",
                "normalized_finish_reason": "stop",
                "finish_state": "complete",
            },
            "stop",
            "completed",
        ),
        (
            {
                "finish_reason": "max_tokens",
                "normalized_finish_reason": "length",
            },
            "length",
            "incomplete",
        ),
        (
            {
                "finish_reason": "pause_turn",
                "normalized_finish_reason": "other",
                "finish_state": "suspended",
            },
            "pause_turn",
            "incomplete",
        ),
        (
            {
                "finish_reason": "refusal",
                "normalized_finish_reason": "refusal",
            },
            "refusal",
            "failed",
        ),
        (
            {"finish_reason": "completed", "normalized_finish_reason": "tool_call"},
            "tool_call",
            "completed",
        ),
        (
            {"finish_reason": "incomplete", "normalized_finish_reason": "length"},
            "length",
            "incomplete",
        ),
    ],
)
def test_finish_reason_normalization_and_status(
    metadata, expected_reason, expected_status
):
    message = AIMessage(content="x", response_metadata=metadata)

    reason = text_ai_finish_reason.finish_reason_of(message)

    assert reason == expected_reason
    assert text_ai_finish_reason.status_for_finish_reason(reason) == expected_status


def test_json_instruction_is_appended_to_an_existing_system_message():
    messages = [
        SystemMessage(content="Be helpful."),
        HumanMessage(content="Hello"),
    ]

    updated = text_ai_json_output.with_json_instruction(messages)

    assert updated[0].content == "Be helpful.\nReturn your response in valid JSON format."
    assert updated[1].content == "Hello"


# ---------------------------------------------------------------------------
# Messages and files
# ---------------------------------------------------------------------------


def test_response_schemas_omit_tools_when_absent_and_include_when_empty():
    from app.features.litellm.core.schemas import LLMGenerationResponse
    from app.features.llm_providers.llm_providers_schemas import LLMResponse

    v1_without = LLMResponse(provider="openai", model="m", output="x").model_dump()
    v1_with = LLMResponse(
        provider="openai", model="m", output="x", tools=[]
    ).model_dump()
    v2_without = LLMGenerationResponse(
        provider="openai", model="m", output="x"
    ).model_dump()
    v2_with = LLMGenerationResponse(
        provider="openai", model="m", output="x", tools=[]
    ).model_dump()
    v2_cache_write = LLMGenerationResponse(
        provider="anthropic", model="m", output="x", cache_write_tokens=4
    ).model_dump()

    assert "tools" not in v1_without
    assert v1_with["tools"] == []
    assert "tools" not in v2_without
    assert "cache_write_tokens" not in v2_without
    assert v2_with["tools"] == []
    assert v2_cache_write["cache_write_tokens"] == 4


def test_v2_kb_integration_maps_gemini_to_legacy_provider():
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.kb_integration import _to_legacy_request

    req = LLMGenerationRequest(
        provider="gemini",
        model="gemini-2.5-flash",
        input="hi",
        kb_names=["kb"],
    )

    legacy = _to_legacy_request(req)

    assert legacy.provider == "googlegemini"
    assert legacy.kb_names == ["kb"]


def test_files_are_attached_as_standard_content_blocks(monkeypatch):
    monkeypatch.setattr(text_ai_messages, "file_to_base64", lambda value: value)
    image = "data:image/png;base64,iVBORw0KGgo="
    pdf = "data:application/pdf;base64,JVBERi0xLjQ="
    request = _request(
        tool_config=[],
        input=[
            LLMMessage(role="system", content="Be brief."),
            LLMMessage(role="user", content="Read these."),
        ],
        files=[image, pdf],
    )

    messages = build_text_ai_messages(request)

    assert [type(message).__name__ for message in messages] == ["SystemMessage", "HumanMessage"]
    blocks = messages[1].content
    assert blocks[0] == {"type": "text", "text": "Read these."}
    assert {"type": "image", "base64": "iVBORw0KGgo=", "mime_type": "image/png"} in blocks
    assert {
        "type": "file",
        "base64": "JVBERi0xLjQ=",
        "mime_type": "application/pdf",
        "filename": "file.pdf",
    } in blocks


# ---------------------------------------------------------------------------
# Provider wiring
# ---------------------------------------------------------------------------


def test_model_factory_passes_text_ai_option_for_all_supported_providers(monkeypatch):
    calls = []

    def fake_provider(name):
        def fake(*, user, llm_request, **kwargs):
            calls.append((name, kwargs))
            return SimpleNamespace(name=name)

        return fake

    for name in (
        "create_openai_model",
        "create_anthropic_model",
        "create_gemini_model",
        "create_openrouter_model",
    ):
        monkeypatch.setattr(model_factory, name, fake_provider(name))

    for provider in ("openai", "anthropic", "googlegemini", "gemini", "openrouter"):
        model_factory.create_chat_model(
            LLMRequest(provider=provider if provider != "gemini" else "googlegemini", model="m", input="hi"),
            _user(),
            apply_reasoning_effort=True,
        )

    assert calls == [
        ("create_openai_model", {}),
        ("create_anthropic_model", {"apply_reasoning_effort": True}),
        ("create_gemini_model", {"apply_reasoning_effort": True}),
        ("create_gemini_model", {"apply_reasoning_effort": True}),
        ("create_openrouter_model", {"apply_reasoning_effort": True}),
    ]


def test_text_ai_reasoning_effort_reaches_providers():
    from unittest.mock import patch

    from app.features.langgraph.providers.anthropic_provider import create_anthropic_model
    from app.features.langgraph.providers.gemini_provider import create_gemini_model
    from app.features.langgraph.providers.openrouter_provider import create_openrouter_model

    user = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None)
    credential = {"data": {"ApiKey": "key", "Url": "https://example.com/v1"}}

    anthropic_request = SimpleNamespace(
        action="AgentExecution",
        credential_name="cred",
        model="claude-opus-4-8",
        max_output_tokens=512,
        reasoning_effort="high",
        is_voice_agent=False,
    )
    with patch(
        "app.features.langgraph.providers.anthropic_provider.VaultCredentialManager"
    ) as manager:
        manager.return_value.get_vault_credential_secret_by_name.return_value = credential
        anthropic_model = create_anthropic_model(
            anthropic_request, user, apply_reasoning_effort=True
        )
    anthropic_payload = anthropic_model._get_request_payload([("user", "hi")])
    payload = {**anthropic_payload, **(anthropic_payload.get("extra_body") or {})}
    assert payload["thinking"] == {"type": "adaptive"}
    assert payload["output_config"] == {"effort": "high"}

    gemini_request = SimpleNamespace(
        credential_name="cred",
        model="gemini-3.8-flash",
        max_output_tokens=None,
        reasoning_effort="low",
        is_voice_agent=False,
    )
    with patch(
        "app.features.langgraph.providers.gemini_provider.VaultCredentialManager"
    ) as manager:
        manager.return_value.get_vault_credential_secret_by_name.return_value = credential
        gemini_model = create_gemini_model(gemini_request, user, apply_reasoning_effort=True)
    assert gemini_model.thinking_level == "low"

    openrouter_request = SimpleNamespace(
        credential_name="cred",
        model="google/gemini-3.8-flash",
        max_output_tokens=None,
        reasoning_effort="low",
        is_voice_agent=False,
    )
    with patch(
        "app.features.langgraph.providers.openrouter_provider.VaultCredentialManager"
    ) as manager:
        manager.return_value.get_vault_credential_secret_by_name.return_value = credential
        openrouter_model = create_openrouter_model(
            openrouter_request, user, apply_reasoning_effort=True
        )
    assert openrouter_model.reasoning == {"effort": "low"}


# ---------------------------------------------------------------------------
# v1 route wiring
# ---------------------------------------------------------------------------


def test_v1_route_routes_text_ai_tools_and_posts_usage_once(monkeypatch):
    import app.features.langgraph.services.credit_usage_service as credit_module
    import app.features.litellm.core.credit_utils as credit_utils
    import app.features.llm_providers.llm_providers_routes as routes

    result = TextAIToolResult(
        output="final",
        finish_reason="stop",
        status="completed",
        input_tokens=12,
        input_cached_tokens=2,
        cache_write_tokens=4,
        output_tokens=4,
        output_reasoning_tokens=1,
        tools=[
            {
                "tool_call_id": "c1",
                "name": "echo_tool",
                "args": {"text": "hi"},
                "content": "echo:hi",
                "status": "success",
            }
        ],
        time_taken=0.25,
    )
    seen = {}

    async def fake_runner(llm_request, user):
        seen["request"] = llm_request
        seen["user"] = user
        return result

    monkeypatch.setattr(runner, "run_text_ai_tools", fake_runner)
    monkeypatch.setattr(runner, "supports_text_ai_tools", lambda provider: True)

    provider_called = []

    class FakeProvider:
        async def generate_llm_response(self, llm_request, user):
            provider_called.append(True)
            raise AssertionError("existing provider path should not run")

    monkeypatch.setattr(routes, "get_provider_for_request", lambda *_: FakeProvider())
    posted = []

    class FakeUsage:
        def post_usage(self, **kwargs):
            posted.append(("platform", kwargs))

        def post_byok_usage(self, **kwargs):
            posted.append(("byok", kwargs))

    monkeypatch.setattr(credit_module, "credit_usage_service", FakeUsage())
    monkeypatch.setattr(credit_utils, "agent_has_fixed_credits", lambda *_: False)

    request = _request()
    response = asyncio.run(routes.generate_llm_response_route(request, _user()))

    assert seen["request"] is request
    assert response.output == "final"
    assert response.tools == result.tools
    assert response.status == "completed"
    assert response.finish_reason == "stop"
    assert response.input_tokens == 12
    assert response.input_cached_tokens == 2
    assert response.cache_write_tokens == 4
    assert response.output_tokens == 4
    assert response.output_reasoning_tokens == 1
    assert response.time_taken == 0.25
    assert provider_called == []
    assert len(posted) == 1
    assert posted[0][0] == "platform"
    assert posted[0][1]["response"].input_tokens == 12


def test_v1_route_returns_failed_response_when_tool_runner_fails(monkeypatch):
    import app.features.langgraph.services.credit_usage_service as credit_module
    import app.features.llm_providers.llm_providers_routes as routes

    async def failing_runner(llm_request, user):
        raise RuntimeError("provider down for sk-secret-token-123456")

    monkeypatch.setattr(runner, "run_text_ai_tools", failing_runner)
    monkeypatch.setattr(runner, "supports_text_ai_tools", lambda provider: True)
    monkeypatch.setattr(routes, "get_provider_for_request", lambda *_: object())
    posted = []

    class FakeUsage:
        def post_usage(self, **kwargs):
            posted.append("platform")

        def post_byok_usage(self, **kwargs):
            posted.append("byok")

    monkeypatch.setattr(credit_module, "credit_usage_service", FakeUsage())

    response = asyncio.run(
        routes.generate_llm_response_route(_request(), _user())
    )

    assert response.status == "failed"
    assert response.finish_reason == "error"
    assert response.output == ""
    assert "provider down" in response.error
    assert "sk-secret" not in response.error
    assert "tools" not in response.model_dump()
    assert posted == []


def test_v1_route_posts_partial_usage_once_when_tool_runner_fails(monkeypatch):
    import app.features.langgraph.services.credit_usage_service as credit_module
    import app.features.litellm.core.credit_utils as credit_utils
    import app.features.llm_providers.llm_providers_routes as routes

    partial = TextAIToolResult(
        output="",
        status="failed",
        finish_reason="error",
        input_tokens=7,
        input_cached_tokens=2,
        cache_write_tokens=3,
        output_tokens=4,
        tools=[
            {
                "tool_call_id": "c1",
                "name": "echo_tool",
                "args": {"text": "hi"},
                "content": "echo:hi",
                "status": "success",
            }
        ],
        time_taken=0.4,
    )

    async def failing_runner(llm_request, user):
        raise TextAIToolRunError(partial, RuntimeError("provider down"))

    monkeypatch.setattr(runner, "run_text_ai_tools", failing_runner)
    monkeypatch.setattr(runner, "supports_text_ai_tools", lambda provider: True)
    monkeypatch.setattr(routes, "get_provider_for_request", lambda *_: object())
    posted = []

    class FakeUsage:
        def post_usage(self, **kwargs):
            posted.append(("platform", kwargs))

        def post_byok_usage(self, **kwargs):
            posted.append(("byok", kwargs))

    monkeypatch.setattr(credit_module, "credit_usage_service", FakeUsage())
    monkeypatch.setattr(credit_utils, "agent_has_fixed_credits", lambda *_: False)

    response = asyncio.run(
        routes.generate_llm_response_route(_request(), _user())
    )

    assert response.status == "failed"
    assert response.finish_reason == "error"
    assert response.output == ""
    assert response.tools == partial.tools
    assert response.input_tokens == 7
    assert response.input_cached_tokens == 2
    assert response.cache_write_tokens == 3
    assert response.output_tokens == 4
    assert response.time_taken == 0.4
    assert [kind for kind, _ in posted] == ["platform"]
    assert posted[0][1]["response"].input_tokens == 7


def test_v1_route_propagates_runner_http_exception(monkeypatch):
    import app.features.llm_providers.llm_providers_routes as routes

    async def failing_runner(llm_request, user):
        raise HTTPException(status_code=400, detail="bad schema")

    monkeypatch.setattr(runner, "run_text_ai_tools", failing_runner)
    monkeypatch.setattr(runner, "supports_text_ai_tools", lambda provider: True)
    monkeypatch.setattr(routes, "get_provider_for_request", lambda *_: object())

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(routes.generate_llm_response_route(_request(), _user()))

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "bad schema"


def test_v1_route_posts_byok_usage_once(monkeypatch):
    import app.features.langgraph.services.credit_usage_service as credit_module
    import app.features.llm_providers.llm_providers_routes as routes

    result = TextAIToolResult(output="final", input_tokens=3, output_tokens=1)
    monkeypatch.setattr(
        runner, "run_text_ai_tools", lambda *_: _async_value(result)
    )
    monkeypatch.setattr(runner, "supports_text_ai_tools", lambda provider: True)
    monkeypatch.setattr(routes, "get_provider_for_request", lambda *_: object())
    posted = []

    class FakeUsage:
        def post_usage(self, **kwargs):
            posted.append(("platform", kwargs))

        def post_byok_usage(self, **kwargs):
            posted.append(("byok", kwargs))

    monkeypatch.setattr(credit_module, "credit_usage_service", FakeUsage())
    request = _request(
        credential_name="my-key",
        tool_config=[
            ToolConfig(
                tool="outlook",
                credential_name="work-cred",
                actions=[ToolAction(action="send_email", approval="auto")],
            )
        ],
    )

    asyncio.run(routes.generate_llm_response_route(request, _user()))

    assert [item[0] for item in posted] == ["byok"]


async def _async_value(value):
    return value


@pytest.mark.parametrize(
    "overrides",
    [
        {"tool_config": []},
        {"is_chat_agent": True},
        {"provider": "ollama"},
        {"provider": "deepinfra"},
    ],
)
def test_v1_route_keeps_existing_path_without_supported_text_ai_tools(
    monkeypatch, overrides
):
    import app.features.llm_providers.llm_providers_routes as routes

    async def unexpected(*args, **kwargs):
        raise AssertionError("tool runner should not run")

    monkeypatch.setattr(runner, "run_text_ai_tools", unexpected)
    monkeypatch.setattr(routes, "get_provider_for_request", lambda *_: object())
    sentinel = object()
    called = []

    class FakeProvider:
        async def generate_llm_response(self, llm_request, user):
            called.append(True)
            return sentinel

    monkeypatch.setattr(routes, "get_provider_for_request", lambda *_: FakeProvider())

    request = _request(**overrides)
    response = asyncio.run(routes.generate_llm_response_route(request, _user()))

    assert response is sentinel
    assert called == [True]


def test_v1_route_keeps_streaming_on_existing_path(monkeypatch):
    import app.features.llm_providers.llm_providers_routes as routes

    monkeypatch.setattr(
        runner,
        "run_text_ai_tools",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("runner called")),
    )
    monkeypatch.setattr(routes, "get_provider_for_request", lambda *_: object())

    async def empty_stream():
        if False:
            yield ""

    async def fake_start_streaming(*args):
        return "job-1", empty_stream

    monkeypatch.setattr(routes, "start_llm_streaming_job", fake_start_streaming)
    request = _request(stream=True)

    response = asyncio.run(routes.generate_llm_response_route(request, _user()))

    assert response.status_code == 200
    assert response.headers["X-Job-Id"] == "job-1"


# ---------------------------------------------------------------------------
# v2 route wiring
# ---------------------------------------------------------------------------


def _patch_v2(monkeypatch):
    import app.features.litellm.text_generation.generation_service as gen

    monkeypatch.setattr(gen, "decide", lambda provider, credential=None: {
        "googlegemini": "gemini",
        "google": "gemini",
    }.get(provider, provider))
    monkeypatch.setattr(gen, "validate_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(gen, "check_sufficient_credits", lambda *args, **kwargs: None)

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(gen, "augment_with_kb_context", noop)
    monkeypatch.setattr(gen, "augment_with_skill_context", noop)
    return gen


@pytest.mark.parametrize(
    ("input_provider", "legacy_provider"),
    [
        ("openai", "openai"),
        ("anthropic", "anthropic"),
        ("googlegemini", "googlegemini"),
        ("openrouter", "openrouter"),
    ],
)
def test_v2_generation_routes_supported_text_ai_tools(
    monkeypatch, input_provider, legacy_provider
):
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import GenerationService

    gen = _patch_v2(monkeypatch)
    result = TextAIToolResult(
        output="answer",
        finish_reason="stop",
        status="completed",
        input_tokens=9,
        input_cached_tokens=1,
        cache_write_tokens=4,
        output_tokens=3,
        tools=[
            {
                "tool_call_id": "c1",
                "name": "echo_tool",
                "args": {},
                "content": "echo",
                "status": "success",
            }
        ],
        time_taken=0.1,
    )
    seen = {}

    async def fake_runner(llm_request, user):
        seen["request"] = llm_request
        seen["user"] = user
        return result

    monkeypatch.setattr(runner, "run_text_ai_tools", fake_runner)
    posted = []
    monkeypatch.setattr(
        gen,
        "_post_credit_usage",
        lambda req, resp, user: posted.append(("credit", resp)),
    )
    monkeypatch.setattr(
        gen, "_post_byok_usage", lambda req, resp, user: posted.append(("byok", resp))
    )

    req = LLMGenerationRequest(
        provider=input_provider,
        model="m",
        input="Do the thing",
        tool_config=[
            {
                "tool": "outlook",
                "credential_name": "work-cred",
                "actions": [
                    {"action": "send_email", "approval": "auto"},
                    {"action": "read_email", "approval": "human"},
                ],
            }
        ],
        is_json_output=False,
        ref_type="Agent",
        ref_id="agent-1",
        ref_name="Agent One",
        action="AgentExecution",
    )

    response = asyncio.run(GenerationService().generate(req, _user()))

    assert seen["request"].provider == legacy_provider
    assert seen["request"].tool_config[0].actions[0].action == "send_email"
    assert seen["request"].is_chat_agent is False
    assert response.provider == ("gemini" if input_provider == "googlegemini" else input_provider)
    assert response.output == "answer"
    assert response.tools == result.tools
    assert response.status == "completed"
    assert response.input_tokens == 9
    assert response.input_cached_tokens == 1
    assert response.cache_write_tokens == 4
    assert response.output_tokens == 3
    assert [kind for kind, _ in posted] == ["credit", "byok"]
    assert posted[0][1] is response


def test_v2_tool_runner_failure_posts_partial_usage_before_raising(monkeypatch):
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import GenerationService

    gen = _patch_v2(monkeypatch)
    partial = TextAIToolResult(
        output="",
        status="failed",
        finish_reason="error",
        input_tokens=7,
        input_cached_tokens=2,
        cache_write_tokens=3,
        output_tokens=4,
        tools=[
            {
                "tool_call_id": "c1",
                "name": "echo_tool",
                "args": {"text": "hi"},
                "content": "echo:hi",
                "status": "success",
            }
        ],
        time_taken=0.4,
    )

    async def failing_runner(llm_request, user):
        raise TextAIToolRunError(partial, RuntimeError("provider down"))

    monkeypatch.setattr(runner, "run_text_ai_tools", failing_runner)
    posted = []
    monkeypatch.setattr(
        gen,
        "_post_credit_usage",
        lambda req, resp, user: posted.append(("credit", resp)),
    )
    monkeypatch.setattr(
        gen,
        "_post_byok_usage",
        lambda req, resp, user: posted.append(("byok", resp)),
    )
    req = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="Do the thing",
        tool_config=[
            {
                "tool": "outlook",
                "credential_name": "work-cred",
                "actions": [{"action": "send_email", "approval": "auto"}],
            }
        ],
    )

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(GenerationService().generate(req, _user()))

    assert exc_info.value.status_code == 502
    assert "provider down" in exc_info.value.detail
    assert [kind for kind, _ in posted] == ["credit", "byok"]
    assert posted[0][1].tools == partial.tools
    assert posted[0][1].input_tokens == 7
    assert posted[0][1].input_cached_tokens == 2
    assert posted[0][1].cache_write_tokens == 3
    assert posted[0][1].output_tokens == 4


def test_v2_tool_runner_failure_redacts_secret_in_502_detail(monkeypatch):
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import GenerationService

    _patch_v2(monkeypatch)

    async def failing_runner(llm_request, user):
        raise RuntimeError("provider down for sk-secret-token-123456")

    monkeypatch.setattr(runner, "run_text_ai_tools", failing_runner)
    req = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="Do the thing",
        tool_config=[
            {
                "tool": "outlook",
                "credential_name": "work-cred",
                "actions": [{"action": "send_email", "approval": "auto"}],
            }
        ],
    )

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(GenerationService().generate(req, _user()))

    assert exc_info.value.status_code == 502
    assert "provider down" in exc_info.value.detail
    assert "sk-secret" not in exc_info.value.detail


def test_v2_normal_generation_failure_redacts_secret_in_502_detail(monkeypatch):
    import app.features.litellm.text_generation.openai_text as openai_text
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import GenerationService

    _patch_v2(monkeypatch)

    async def failing_generate(req, messages, response_format, user):
        raise RuntimeError("provider down for sk-secret-token-123456")

    monkeypatch.setattr(openai_text, "generate", failing_generate)
    req = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="hi",
    )

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(GenerationService().generate(req, _user()))

    assert exc_info.value.status_code == 502
    assert "provider down" in exc_info.value.detail
    assert "sk-secret" not in exc_info.value.detail


def test_v2_non_openai_generation_failure_redacts_secret_in_502_detail(monkeypatch):
    from app.features.litellm.core import litellm_service as litellm_module
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import GenerationService

    gen = _patch_v2(monkeypatch)

    async def failing_acompletion(**kwargs):
        raise RuntimeError("provider down for sk-secret-token-123456")

    monkeypatch.setattr(litellm_module.litellm, "acompletion", failing_acompletion)
    monkeypatch.setattr(
        litellm_module,
        "resolve_credentials",
        lambda *args, **kwargs: SimpleNamespace(kwargs={}, credential_name=None),
    )
    monkeypatch.setattr(gen, "_post_credit_usage", lambda *args: None)
    monkeypatch.setattr(gen, "_post_byok_usage", lambda *args: None)
    req = LLMGenerationRequest(
        provider="deepinfra",
        model="meta-llama/Meta-Llama-3.1-8B-Instruct",
        input="hi",
    )

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(GenerationService().generate(req, _user()))

    assert exc_info.value.status_code == 502
    assert "provider down" in exc_info.value.detail
    assert "sk-secret" not in exc_info.value.detail


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("provider down for sk-secret-token-123456"),
        HTTPException(
            status_code=502, detail="provider down for sk-secret-token-123456"
        ),
    ],
)
def test_v2_streaming_errors_redact_secrets(monkeypatch, error):
    import app.features.litellm.text_generation.generation_service as gen
    from app.features.litellm.core.schemas import LLMGenerationRequest

    _patch_v2(monkeypatch)
    monkeypatch.setattr(gen.v2_job_manager, "is_active", lambda _job: True)

    class FailingLitellm:
        async def chat_completion(self, req, **kwargs):
            raise error

    service = gen.GenerationService()
    service._litellm = FailingLitellm()
    req = LLMGenerationRequest(
        provider="deepinfra",
        model="meta-llama/Meta-Llama-3.1-8B-Instruct",
        input="hi",
        stream=True,
    )

    async def collect():
        _, frames = await service.start_streaming(req, _user())
        return [json.loads(frame) async for frame in frames]

    frames = asyncio.run(collect())

    assert frames[-1]["done"] is True
    assert "provider down" in frames[-1]["error"]
    assert "sk-secret" not in frames[-1]["error"]


def test_v2_usage_records_anthropic_cache_write_tokens(monkeypatch):
    import app.features.litellm.text_generation.generation_service as gen

    captured = []
    monkeypatch.setattr(gen, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(gen, "resolve_credential_name", lambda *_a, **_k: "My Key")
    monkeypatch.setattr(
        gen,
        "post_platform_credit_usage",
        lambda _provider, entries, _token: captured.append(("platform", entries)),
    )
    monkeypatch.setattr(
        gen,
        "post_byok_usage",
        lambda _provider, entries, _token: captured.append(("byok", entries)),
    )
    model = "claude-4.5-haiku-20251001"
    request = gen.LLMGenerationRequest(
        provider="anthropic",
        model=model,
        input="hi",
        ref_type="Agent",
        ref_id="agent-1",
        ref_name="Agent",
        action="AgentExecution",
    )
    response = gen.LLMGenerationResponse(
        provider="anthropic",
        model=model,
        output="hi",
        input_tokens=10,
        input_cached_tokens=3,
        cache_write_tokens=4,
        output_tokens=5,
    )

    gen._post_credit_usage(request, response, _user())
    gen._post_byok_usage(
        request.model_copy(update={"credential_name": "my-key"}), response, _user()
    )

    expected = [
        ("Claude45HaikuInput", 10),
        ("Claude45HaikuCached", 3),
        ("CustomCacheWriteService", 4),
        ("Claude45HaikuOutput", 5),
    ]
    for kind in ("platform", "byok"):
        entries = next(entries for item_kind, entries in captured if item_kind == kind)
        assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in entries] == expected


def test_v2_generation_keeps_chat_agent_on_existing_path(monkeypatch):
    import app.features.litellm.text_generation.openai_text as openai_text
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import GenerationService

    gen = _patch_v2(monkeypatch)

    async def unexpected(*args, **kwargs):
        raise AssertionError("tool runner should not run")

    monkeypatch.setattr(runner, "run_text_ai_tools", unexpected)
    monkeypatch.setattr(gen, "_post_credit_usage", lambda *args: None)
    monkeypatch.setattr(gen, "_post_byok_usage", lambda *args: None)

    async def fake_openai_generate(req, messages, response_format, user):
        return SimpleNamespace(
            output="chat output",
            finish_reason="stop",
            input_tokens=1,
            output_tokens=2,
            input_cached_tokens=0,
        )

    monkeypatch.setattr(openai_text, "generate", fake_openai_generate)
    req = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="hi",
        is_chat_agent=True,
        tool_config=[
            {
                "tool": "outlook",
                "credential_name": "work-cred",
                "actions": [{"action": "send_email", "approval": "auto"}],
            }
        ],
    )

    response = asyncio.run(GenerationService().generate(req, _user()))

    assert response.output == "chat output"
    assert response.tools is None


def test_v2_request_ignores_legacy_object_tool_config():
    from app.features.litellm.core.schemas import LLMGenerationRequest

    request = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="hi",
        tool_config={"tools": [{"name": "translate"}]},
    )

    assert request.tool_config is None


def test_v2_generation_keeps_legacy_object_tool_config_on_existing_path(monkeypatch):
    import app.features.litellm.text_generation.openai_text as openai_text
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import GenerationService

    gen = _patch_v2(monkeypatch)

    async def unexpected(*args, **kwargs):
        raise AssertionError("tool runner should not run")

    monkeypatch.setattr(runner, "run_text_ai_tools", unexpected)
    monkeypatch.setattr(gen, "_post_credit_usage", lambda *args: None)
    monkeypatch.setattr(gen, "_post_byok_usage", lambda *args: None)

    async def fake_openai_generate(req, messages, response_format, user):
        return SimpleNamespace(
            output="legacy output",
            finish_reason="stop",
            input_tokens=1,
            output_tokens=2,
            input_cached_tokens=0,
        )

    monkeypatch.setattr(openai_text, "generate", fake_openai_generate)
    req = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="hi",
        tool_config={"tools": [{"name": "translate"}]},
    )

    response = asyncio.run(GenerationService().generate(req, _user()))

    assert response.output == "legacy output"
    assert response.tools is None


def test_v2_generation_keeps_unsupported_provider_on_existing_path(monkeypatch):
    from app.features.litellm.core.schemas import LLMGenerationRequest
    from app.features.litellm.text_generation.generation_service import GenerationService

    gen = _patch_v2(monkeypatch)

    async def unexpected(*args, **kwargs):
        raise AssertionError("tool runner should not run")

    monkeypatch.setattr(runner, "run_text_ai_tools", unexpected)
    monkeypatch.setattr(gen, "_post_credit_usage", lambda *args: None)
    monkeypatch.setattr(gen, "_post_byok_usage", lambda *args: None)

    seen = {}

    class FakeLitellm:
        async def chat_completion(self, req, messages, response_format, user):
            seen["reasoning_effort"] = req.reasoning_effort
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="ollama output"),
                        finish_reason="stop",
                    )
                ],
                usage={"prompt_tokens": 1, "completion_tokens": 2},
            )

    service = GenerationService()
    service._litellm = FakeLitellm()
    req = LLMGenerationRequest(
        provider="ollama",
        model="llama3",
        input="hi",
        reasoning_effort="medium",
        tool_config=[
            {
                "tool": "outlook",
                "credential_name": "work-cred",
                "actions": [{"action": "send_email", "approval": "auto"}],
            }
        ],
    )

    response = asyncio.run(service.generate(req, _user()))

    assert response.output == "ollama output"
    assert response.tools is None
    assert seen["reasoning_effort"] is None
