"""Anthropic adapter: both text routes go through the official Anthropic library.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_anthropic_sdk_adapter.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fastapi import HTTPException

import app.features.litellm.text_generation.anthropic_text as anthropic_text
import app.features.litellm.text_generation.generation_service as generation_module
import app.features.llm_providers.anthropic_sdk as anthropic_sdk
import app.features.llm_providers.llm_providers_anthropic as legacy_module
from app.core.config import settings
from app.features.litellm.core.schemas import LLMGenerationRequest
from app.features.llm_providers.anthropic_sdk import (
    GENERATION_TIMEOUT_SECONDS,
    build_client,
    model_capabilities,
    normalize_anthropic_base_url,
    readable_error,
)
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.features.llm_providers.llm_providers_schemas import LLMRequest

KEY = "sk-ant-test-secret-key-1234567890"  # gitleaks:allow
TOOL_ONLY_MODEL = "claude-3-haiku-20240307"
BYOK_KEY = "sk-ant-byok-secret-0987654321"  # gitleaks:allow


class _Dumpable:
    def __init__(self, data: dict):
        self._data = data

    def model_dump(self, **_kwargs):
        return self._data


class _FakeStream:
    def __init__(self, events):
        self._events = list(events)
        self.closed = False
        self.consumed = 0

    def __aiter__(self):
        async def run():
            for event in self._events:
                if isinstance(event, BaseException):
                    raise event
                self.consumed += 1
                yield _Dumpable(event) if isinstance(event, dict) else event

        return run()

    async def close(self):
        self.closed = True


class _FakeClient:
    def __init__(self, *, response=None, events=None, error=None):
        self.calls: list[dict] = []
        self.stream: _FakeStream | None = None
        self.entered = 0
        self.exited = 0
        self._response = response
        self._events = events
        self._error = error
        self.messages = SimpleNamespace(create=self._create)

    async def __aenter__(self):
        self.entered += 1
        return self

    async def __aexit__(self, *_exc):
        self.exited += 1
        return False

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        if kwargs.get("stream"):
            self.stream = _FakeStream(self._events or [])
            return self.stream
        return _Dumpable(self._response)


class _User:
    user_id = "user-1"
    access_token = "jwt"
    space_id = "space-1"
    env_type = "dev"
    tenant_id = "tenant-1"
    username = "u"


def _user(tenant: str = "tenant-1", space: str = "space-1") -> _User:
    user = _User()
    user.tenant_id = tenant
    user.space_id = space
    return user


def _run(coro):
    return asyncio.run(coro)


async def _collect(generator):
    return [item async for item in generator]


def _status_error(status: int, message: str, error_type: str = "invalid_request_error") -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": error_type, "message": message}}
    response = httpx2.Response(status, json=body, request=request)
    return anthropic.APIStatusError(message, response=response, body=body)


def _message_response(
    *,
    text: str = "hello",
    content: list[dict] | None = None,
    stop_reason: str = "end_turn",
    input_tokens: int = 10,
    output_tokens: int = 5,
    cache_read: int | None = None,
    cache_create: int | None = None,
    model: str = "claude-haiku-4-5-20251001",
) -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content if content is not None else [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_creation_input_tokens": cache_create,
            "cache_read_input_tokens": cache_read,
        },
    }


def _percent_encode_all(text: str) -> str:
    return "".join(f"%{byte:02X}" for byte in text.encode())


def test_client_pins_the_version_keeps_no_retries_and_normalizes_the_base_url():
    client = build_client(KEY, "https://proxy.example.com/custom/v1/", 123.0)
    assert client.max_retries == 0
    assert client.timeout == 123.0
    assert str(client.base_url).rstrip("/") == "https://proxy.example.com/custom"
    assert client.default_headers["anthropic-version"] == settings.CLAUDE_VERSION
    assert client.default_headers["anthropic-version"] == "2023-06-01"
    assert client.auth_headers == {"Authorization": f"Bearer {KEY}"}
    assert client.auth_token is None
    overridden = build_client(KEY, None, 5.0, anthropic_version="2024-01-01")
    assert overridden.default_headers["anthropic-version"] == "2024-01-01"


def test_base_url_normalization_accepts_stored_urls_with_or_without_v1():
    cases = {
        None: "https://api.anthropic.com",
        "": "https://api.anthropic.com",
        "   ": "https://api.anthropic.com",
        "https://api.anthropic.com/v1": "https://api.anthropic.com",
        "https://api.anthropic.com/v1/": "https://api.anthropic.com",
        "https://api.anthropic.com": "https://api.anthropic.com",
        "https://customer.example.com/proxy/v1": "https://customer.example.com/proxy",
        "https://customer.example.com/proxy/v1/messages": "https://customer.example.com/proxy",
        "https://customer.example.com/proxy/v1/messages/": "https://customer.example.com/proxy",
        "https://customer.example.com/": "https://customer.example.com",
    }
    for raw, expected in cases.items():
        assert normalize_anthropic_base_url(raw) == expected


def test_client_ignores_the_anthropic_environment(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "env-platform-key")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "env-platform-token")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://env.example.com")

    client = build_client(KEY, "https://customer.example.com/v1", GENERATION_TIMEOUT_SECONDS)
    headers = client.auth_headers | client.default_headers

    assert str(client.base_url).rstrip("/") == "https://customer.example.com"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert "env-platform" not in " ".join(str(value) for value in headers.values())
    assert client.auth_token is None

    empty = build_client(None, None, GENERATION_TIMEOUT_SECONDS)
    assert str(empty.base_url).rstrip("/") == "https://api.anthropic.com"
    assert empty.auth_headers == {"Authorization": "Bearer "}
    assert empty.auth_token is None


def test_redirect_is_reported_as_an_error_without_following(monkeypatch):
    requests = []
    client_kwargs = []

    def handler(request):
        requests.append(str(request.url))
        if request.url.host == "customer.example.com":
            return httpx2.Response(307, headers={"Location": "https://target.example.com/v1/messages"}, request=request)
        return httpx2.Response(200, json={"id": "redirect target must not run"}, request=request)

    def client_factory(**kwargs):
        client_kwargs.append(kwargs)
        return httpx2.AsyncClient(transport=httpx2.MockTransport(handler), **kwargs)

    monkeypatch.setattr(anthropic_sdk, "DefaultAsyncHttpxClient", client_factory)

    async def call():
        client = build_client(KEY, "https://customer.example.com/v1", GENERATION_TIMEOUT_SECONDS)
        try:
            return await client.messages.create(model="claude-haiku-4-5-20251001", max_tokens=10, messages=[{"role": "user", "content": "hi"}])
        finally:
            await client.close()

    with pytest.raises(anthropic.APIStatusError) as error:
        _run(call())

    assert client_kwargs == [{"follow_redirects": False}]
    assert requests == ["https://customer.example.com/v1/messages"]
    assert error.value.status_code == 307
    assert readable_error(error.value, KEY) == "Error code: 307"


def test_requests_reach_the_messages_endpoint_once_for_each_stored_url_form():
    captured = []

    def handler(request):
        captured.append((request, json.loads(request.content)))
        return httpx2.Response(
            200,
            json=_message_response(text="ok"),
            request=request,
        )

    async def scenario():
        urls = []
        for raw in (
            "https://api.anthropic.com/v1",
            "https://api.anthropic.com/v1/",
            "https://api.anthropic.com",
            "https://customer.example.com/proxy/v1",
            "https://customer.example.com/proxy/v1/messages",
        ):
            captured.clear()
            http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler), follow_redirects=False)
            client = build_client(KEY, raw, GENERATION_TIMEOUT_SECONDS, http_client=http_client)
            try:
                await client.messages.create(model="claude-haiku-4-5-20251001", max_tokens=10, messages=[{"role": "user", "content": "hi"}])
            finally:
                await client.close()
            urls.append((raw, str(captured[0][0].url), captured[0][0].headers["anthropic-version"]))
        return urls

    observed = _run(scenario())
    assert [url for _raw, url, _version in observed] == [
        "https://api.anthropic.com/v1/messages",
        "https://api.anthropic.com/v1/messages",
        "https://api.anthropic.com/v1/messages",
        "https://customer.example.com/proxy/v1/messages",
        "https://customer.example.com/proxy/v1/messages",
    ]
    assert {version for _raw, _url, version in observed} == {"2023-06-01"}


def test_readable_error_uses_the_provider_message_on_one_line_and_removes_the_key():
    assert readable_error(_status_error(401, "invalid x-api-key", "authentication_error"), KEY) == "invalid x-api-key"
    assert readable_error(_status_error(401, f"bad key {KEY}"), KEY) == "bad key [hidden]"
    assert readable_error(_status_error(401, f"bad key {_percent_encode_all(KEY)}"), KEY) == "bad key [hidden]"
    assert readable_error(_status_error(429, "line one\nline two"), KEY) == "line one line two"
    assert readable_error(_status_error(404, "model: nope"), KEY) == "model: nope"
    assert readable_error(_status_error(529, "Overloaded"), KEY) == "Overloaded"

    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    plain = anthropic.APIStatusError(
        "raw internal body",
        response=httpx2.Response(500, text="<html>internal body</html>", request=request),
        body="<html>internal body</html>",
    )
    assert readable_error(plain, KEY) == "Error code: 500"

    connection = anthropic.APIConnectionError(
        message=f"Connection to unreachable.invalid failed: connection refused {KEY}",
        request=request,
    )
    assert readable_error(connection, KEY) == "Connection to unreachable.invalid failed: connection refused [hidden]"


def test_large_non_streaming_output_works_through_the_real_sdk():
    captured = []

    def handler(request):
        captured.append((request, json.loads(request.content)))
        return httpx2.Response(200, json=_message_response(text="long answer"), request=request)

    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(
            anthropic_sdk,
            "DefaultAsyncHttpxClient",
            lambda **kwargs: httpx2.AsyncClient(transport=httpx2.MockTransport(handler), **kwargs),
        )

        async def call():
            client = build_client(KEY, "https://api.anthropic.com/v1", GENERATION_TIMEOUT_SECONDS)
            try:
                return await client.messages.create(
                    model="claude-sonnet-5",
                    max_tokens=128000,
                    messages=[{"role": "user", "content": "hi"}],
                )
            finally:
                await client.close()

        response = _run(call())
    finally:
        monkeypatch.undo()

    assert response.content[0].text == "long answer"
    request, body = captured[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert body["max_tokens"] == 128000
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert request.headers["authorization"] == f"Bearer {KEY}"


def test_model_capabilities_follow_the_model_catalog():
    haiku = model_capabilities("claude-haiku-4-5-20251001")
    assert haiku == {
        "adaptive_thinking": False,
        "forced_tool_use_unsupported": False,
        "between_tools_thinking": False,
        "thinking_always_on": False,
        "thinking_on_by_default": False,
        "mid_conversation_system": False,
    }

    sonnet_4_6 = model_capabilities("claude-sonnet-4-6")
    assert sonnet_4_6["adaptive_thinking"] is True
    assert sonnet_4_6["thinking_on_by_default"] is False
    assert sonnet_4_6["mid_conversation_system"] is False

    sonnet_5 = model_capabilities("claude-sonnet-5")
    assert sonnet_5["adaptive_thinking"] is True
    assert sonnet_5["forced_tool_use_unsupported"] is False
    assert sonnet_5["thinking_on_by_default"] is True
    assert sonnet_5["mid_conversation_system"] is True

    sonnet_5_5 = model_capabilities("claude-sonnet-5-5")
    assert sonnet_5_5["forced_tool_use_unsupported"] is True
    assert sonnet_5_5["between_tools_thinking"] is True
    assert sonnet_5_5["thinking_always_on"] is True
    assert sonnet_5_5["mid_conversation_system"] is True

    sonnet_5_6 = model_capabilities("claude-sonnet-5-6")
    assert sonnet_5_6["forced_tool_use_unsupported"] is False
    assert sonnet_5_6["between_tools_thinking"] is True
    assert sonnet_5_6["thinking_always_on"] is True
    assert sonnet_5_6["thinking_on_by_default"] is True
    assert sonnet_5_6["mid_conversation_system"] is True

    assert model_capabilities("anthropic/claude-sonnet-5-5") == sonnet_5_5
    assert model_capabilities("claude-sonnet-4.6")["adaptive_thinking"] is True
    assert model_capabilities("claude-4.5-sonnet-20250929") == model_capabilities("claude-sonnet-4-5-20250929")
    assert model_capabilities("anthropic/claude-4.5-haiku-20251001") == haiku


def _legacy_provider(monkeypatch, client, *, credits_ok=True, fixed_credits=False):
    built = {}
    posted = {"credit": [], "byok": []}

    def fake_build(api_key, base_url, timeout, http_client=None, anthropic_version=None):
        built.update(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            http_client=http_client,
            anthropic_version=anthropic_version,
        )
        return client

    monkeypatch.setattr(legacy_module, "build_client", fake_build)
    monkeypatch.setattr(legacy_module, "agent_has_fixed_credits", lambda *_a: fixed_credits)
    monkeypatch.setattr(legacy_module.CreditManagerService, "has_sufficient_credits", lambda *_a, **_k: credits_ok)
    monkeypatch.setattr(
        legacy_module.CreditManagerService,
        "post_credit_usage",
        lambda _self, **kwargs: posted["credit"].append(kwargs["request"]),
    )
    monkeypatch.setattr(
        legacy_module.ByokUsageManager,
        "post_byok_usage",
        lambda _self, **kwargs: posted["byok"].append(kwargs["request"]),
    )
    monkeypatch.setattr(legacy_module, "resolve_credential_name", lambda *_a, **_k: "My Key")
    provider = legacy_module.AnthropicProvider(
        api_url="https://api.anthropic.com/v1",
        api_key=KEY,
        anthropic_version="2023-06-01",
    )
    return provider, built, posted


def _legacy_request(**overrides):
    values = {
        "provider": "anthropic",
        "model": "claude-haiku-4-5-20251001",
        "input": "hi",
        "ref_type": "Agent",
        "ref_id": "agent-1",
        "ref_name": "Support Agent",
        "action": "AgentExecution",
    }
    values.update(overrides)
    return LLMRequest(**values)


def test_legacy_generate_uses_the_sdk_and_records_all_token_kinds(monkeypatch):
    client = _FakeClient(
        response=_message_response(
            text="hello",
            input_tokens=10,
            output_tokens=5,
            cache_read=3,
            cache_create=4,
        )
    )
    provider, built, posted = _legacy_provider(monkeypatch, client)
    request = _legacy_request(max_output_tokens=100, reasoning_effort="high")

    response = _run(provider.generate_llm_response(request, _User()))

    assert built == {
        "api_key": KEY,
        "base_url": "https://api.anthropic.com/v1",
        "timeout": GENERATION_TIMEOUT_SECONDS,
        "http_client": None,
        "anthropic_version": "2023-06-01",
    }
    call = client.calls[0]
    assert call == {
        "model": "claude-haiku-4-5-20251001",
        "messages": [{"role": "user", "content": "hi"}],
        "max_tokens": 100,
    }
    assert "stream" not in call
    assert (response.output, response.status, response.finish_reason) == ("hello", "completed", "end_turn")
    assert (response.input_tokens, response.input_cached_tokens, response.cache_write_tokens, response.output_tokens) == (10, 3, 4, 5)
    assert response.output_reasoning_tokens == 0
    assert len(posted["credit"]) == 1
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in posted["credit"][0]] == [
        ("CustomInputService", 10),
        ("CustomOutputService", 5),
        ("CustomCacheReadService", 3),
        ("CustomCacheWriteService", 4),
    ]
    assert posted["byok"] == []


def test_legacy_generate_sends_files_schema_suffix_and_never_sampling_or_thinking(monkeypatch):
    client = _FakeClient(response=_message_response(text='{"a": 1}'))
    provider, _built, _posted = _legacy_provider(monkeypatch, client)

    def fake_file_to_base64(value):
        return "data:image/png;base64,AAAA" if value == "picture" else "data:application/pdf;base64,BBBB"

    monkeypatch.setattr(legacy_module, "file_to_base64", fake_file_to_base64)
    schema = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]}
    request = _legacy_request(
        model="claude-haiku-4-5-20251001/8000",
        input="look",
        files=["picture", "document"],
        json_schema=schema,
        is_json_output=True,
        reasoning_effort="bogus",
    )

    response = _run(provider.generate_llm_response(request, _User()))

    call = client.calls[0]
    assert call["model"] == "claude-haiku-4-5-20251001"
    assert call["max_tokens"] == 8000
    assert "temperature" not in call and "top_p" not in call
    assert "thinking" not in call and "output_config" not in call
    content = call["messages"][0]["content"]
    assert content[0]["type"] == "text"
    assert content[0]["text"].startswith("look")
    assert "Return ONLY valid JSON matching this schema:" in content[0]["text"]
    assert json.dumps(schema, indent=2) in content[0]["text"]
    assert content[1] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
    assert content[2] == {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "BBBB"}}
    assert response.output == {"a": 1}
    assert response.status == "completed"


def test_legacy_request_params_map_roles_max_tokens_and_ignore_extra_options(monkeypatch):
    provider, _built, _posted = _legacy_provider(monkeypatch, _FakeClient(response=_message_response()))

    plain = provider._create_request_params(_legacy_request(model="claude-sonnet-5"))
    assert plain["model"] == "claude-sonnet-5"
    assert plain["max_tokens"] is anthropic.omit

    suffixed = provider._create_request_params(_legacy_request(model="claude-sonnet-5/1234"))
    assert (suffixed["model"], suffixed["max_tokens"]) == ("claude-sonnet-5", 1234)

    explicit = provider._create_request_params(
        _legacy_request(model="claude-sonnet-5/1234", max_output_tokens=77, reasoning_effort="high")
    )
    assert (explicit["model"], explicit["max_tokens"]) == ("claude-sonnet-5", 77)
    assert "thinking" not in explicit and "output_config" not in explicit

    messages = provider._create_request_params(
        _legacy_request(
            input=[
                {"role": "system", "content": "rules"},
                {"role": "user", "content": "hi"},
                {"role": "model", "content": "earlier"},
            ]
        )
    )["messages"]
    assert messages == [
        {"role": "assistant", "content": "rules"},
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "earlier"},
    ]


def test_legacy_generate_failure_is_a_failed_response_without_the_key(monkeypatch):
    client = _FakeClient(error=_status_error(401, f"invalid x-api-key {KEY}", "authentication_error"))
    provider, _built, posted = _legacy_provider(monkeypatch, client)

    response = _run(provider.generate_llm_response(_legacy_request(), _User()))

    assert response.status == "failed" and response.finish_reason == "error"
    assert response.error == "invalid x-api-key [hidden]"
    assert KEY not in response.error
    assert responses_single_line(response.error)
    assert len(client.calls) == 1
    assert posted["credit"] == []


def responses_single_line(text: str) -> bool:
    return "\n" not in text and "\r" not in text


def test_legacy_stream_yields_deltas_then_final_and_closes_the_stream(monkeypatch):
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 999, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "a"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "b"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {
            "input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 3,
            "cache_creation_input_tokens": 4, "reasoning_tokens": 2,
        }},
        {"type": "message_stop"},
    ]
    client = _FakeClient(events=events)
    provider, _built, posted = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    assert client.calls[0]["stream"] is True
    assert client.calls[0]["max_tokens"] is anthropic.omit
    assert [json.loads(frame).get("output") for frame in frames] == ["a", "b", "ab"]
    final = json.loads(frames[-1])
    assert (final["status"], final["finish_reason"]) == ("completed", "end_turn")
    assert (final["input_tokens"], final["input_cached_tokens"], final["cache_write_tokens"], final["output_tokens"]) == (10, 3, 4, 5)
    assert final["output_reasoning_tokens"] == 2
    assert client.stream.closed
    assert len(posted["credit"]) == 1


def test_legacy_stream_keeps_message_start_usage_when_delta_only_reports_output_tokens(monkeypatch):
    events = [
        {"type": "message_start", "message": {"usage": {
            "input_tokens": 1000, "cache_read_input_tokens": 500,
            "cache_creation_input_tokens": 50, "output_tokens": 1,
        }}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "ok"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 50}},
        {"type": "message_stop"},
    ]
    client = _FakeClient(events=events)
    provider, _built, posted = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    final = json.loads(frames[-1])
    assert (final["input_tokens"], final["input_cached_tokens"], final["cache_write_tokens"], final["output_tokens"]) == (
        1000,
        500,
        50,
        50,
    )
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in posted["credit"][0]] == [
        ("CustomInputService", 1000),
        ("CustomOutputService", 50),
        ("CustomCacheReadService", 500),
        ("CustomCacheWriteService", 50),
    ]


def test_legacy_stream_json_output_suppresses_deltas_and_parses_the_final_frame(monkeypatch):
    events = [
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "```json\n"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": '{"a": 1}\n```'}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"},
    ]
    client = _FakeClient(events=events)
    provider, _built, _posted = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True, is_json_output=True), "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    assert len(frames) == 1
    final = json.loads(frames[0])
    assert final["output"] == {"a": 1}
    assert final["status"] == "completed"


def test_legacy_stream_cancellation_closes_the_stream_without_a_final_frame(monkeypatch):
    events = [
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "a"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "b"}},
    ]
    client = _FakeClient(events=events)
    provider, _built, posted = _legacy_provider(monkeypatch, client)
    frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-gone", _User())))

    assert frames == []
    assert client.stream.closed
    assert posted["credit"] == []

    client = _FakeClient(events=events)
    provider, _built, _posted = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-2"] = object()
    try:
        async def run():
            stream = provider.stream_llm_response(_legacy_request(stream=True), "job-2", _User())
            first = await stream.__anext__()
            active_llm_jobs.pop("job-2")
            rest = [frame async for frame in stream]
            return first, rest

        first, rest = _run(run())
    finally:
        active_llm_jobs.pop("job-2", None)

    assert json.loads(first)["output"] == "a"
    assert rest == []
    assert client.stream.closed


def test_legacy_stream_failure_yields_a_failed_frame_without_the_key(monkeypatch):
    error = _status_error(429, f"rate limit reached {KEY}", "rate_limit_error")
    client = _FakeClient(events=[{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "a"}}, error])
    provider, _built, _posted = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    assert [json.loads(frame).get("output") for frame in frames[:-1]] == ["a"]
    final = json.loads(frames[-1])
    assert (final["status"], final["finish_reason"]) == ("failed", "error")
    assert final["error"] == "rate limit reached [hidden]"
    assert KEY not in final["error"]
    assert client.stream.closed

    create_client = _FakeClient(error=_status_error(401, f"invalid x-api-key {KEY}", "authentication_error"))
    provider, _built, _posted = _legacy_provider(monkeypatch, create_client)
    active_llm_jobs["job-2"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-2", _User())))
    finally:
        active_llm_jobs.pop("job-2", None)
    assert len(frames) == 1 and json.loads(frames[0])["error"] == "invalid x-api-key [hidden]"


def _install_vault(monkeypatch, credential):
    calls = []

    class _FakeVault:
        def get_vault_credential_secret_by_name(self, **kwargs):
            calls.append(kwargs)
            return credential

    monkeypatch.setattr(legacy_module, "VaultCredentialManager", _FakeVault)
    return calls


def test_legacy_byok_uses_the_credential_key_url_and_records_byok_usage(monkeypatch):
    calls = _install_vault(
        monkeypatch,
        {"data": {"ApiKey": BYOK_KEY, "Url": "https://proxy.example.com/custom/v1"}},
    )
    client = _FakeClient(response=_message_response(text="hello"))
    provider, built, posted = _legacy_provider(monkeypatch, client)
    request = _legacy_request(credential_name="my-key")

    response = _run(provider.generate_llm_response(request, _User()))

    assert calls[0]["credential"] == "my-key"
    assert calls[0]["provider"] == "anthropic"
    assert calls[0]["model"] == "claude-haiku-4-5-20251001"
    assert calls[0]["capability"] == "text"
    assert calls[0]["model_call"] is True
    assert (built["api_key"], built["base_url"]) == (BYOK_KEY, "https://proxy.example.com/custom/v1")
    assert response.status == "completed"
    assert posted["credit"] == []
    assert len(posted["byok"]) == 1
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in posted["byok"][0]] == [
        ("CustomInputService", 10),
        ("CustomOutputService", 5),
    ]
    assert posted["byok"][0][0]["CredentialName"] == "My Key"
    assert posted["byok"][0][0]["Provider"] == "anthropic"

    host_vault = _install_vault(monkeypatch, {"data": {"ApiKey": BYOK_KEY, "Host": "https://host.example.com"}})
    host_client = _FakeClient(response=_message_response())
    provider, built, posted = _legacy_provider(monkeypatch, host_client)
    _run(provider.generate_llm_response(_legacy_request(credential_name="my-key"), _User()))
    assert host_vault and built["base_url"] == "https://host.example.com"


def test_legacy_byok_missing_key_or_credential_is_refused_before_calling(monkeypatch):
    _install_vault(monkeypatch, {"data": {"Url": "https://proxy.example.com/v1"}})
    client = _FakeClient(response=_message_response())
    provider, _built, _posted = _legacy_provider(monkeypatch, client)

    with pytest.raises(HTTPException) as error:
        _run(provider.generate_llm_response(_legacy_request(credential_name="my-key"), _User()))
    assert error.value.status_code == 400
    assert error.value.detail == "BYOK credential 'my-key' is missing an API key."
    assert client.calls == []

    _install_vault(monkeypatch, None)
    with pytest.raises(HTTPException) as error:
        _run(provider.generate_llm_response(_legacy_request(credential_name="my-key"), _User()))
    assert error.value.status_code == 400
    assert "Verify the name and that you have access in the 'dev' environment." in error.value.detail

    with pytest.raises(HTTPException) as error:
        _run(_collect(provider.stream_llm_response(_legacy_request(stream=True, credential_name="my-key"), "job-1", _User())))
    assert error.value.status_code == 400
    assert "Verify the provider and that you have it in the current environment." in error.value.detail
    assert client.calls == []


def test_legacy_platform_credits_are_checked_before_the_call_and_fixed_credits_skip_posting(monkeypatch):
    client = _FakeClient(response=_message_response())
    provider, _built, _posted = _legacy_provider(monkeypatch, client, credits_ok=False)
    with pytest.raises(HTTPException) as error:
        _run(provider.generate_llm_response(_legacy_request(), _User()))
    assert error.value.status_code == 400
    assert error.value.detail == "Insufficient credits to continue. Please top up your credits."
    assert client.calls == []

    client = _FakeClient(response=_message_response())
    provider, _built, posted = _legacy_provider(monkeypatch, client, fixed_credits=True)
    response = _run(provider.generate_llm_response(_legacy_request(), _User()))
    assert response.status == "completed" and posted["credit"] == []


def test_legacy_route_works_through_the_real_sdk(monkeypatch):
    requests = []
    sse = (
        'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_1","type":"message","role":"assistant","model":"claude-haiku-4-5-20251001","content":[],"stop_reason":null,"stop_sequence":null,"usage":{"input_tokens":99,"output_tokens":1}}}\n\n'
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n'
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"hel"}}\n\n'
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"lo"}}\n\n'
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n'
        'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn","stop_sequence":null},"usage":{"input_tokens":3,"output_tokens":2,"cache_read_input_tokens":1,"cache_creation_input_tokens":4}}\n\n'
        'event: message_stop\ndata: {"type":"message_stop"}\n\n'
    )

    def handler(request):
        body = json.loads(request.content)
        requests.append((str(request.url), body, request.headers))
        if body.get("stream"):
            return httpx2.Response(
                200,
                text=sse,
                headers={"content-type": "text/event-stream"},
                request=request,
            )
        return httpx2.Response(200, json=_message_response(text="hello"), request=request)

    monkeypatch.setattr(
        anthropic_sdk,
        "DefaultAsyncHttpxClient",
        lambda **kwargs: httpx2.AsyncClient(transport=httpx2.MockTransport(handler), **kwargs),
    )
    monkeypatch.setattr(legacy_module, "agent_has_fixed_credits", lambda *_a: True)
    monkeypatch.setattr(legacy_module.CreditManagerService, "has_sufficient_credits", lambda *_a, **_k: True)
    provider = legacy_module.AnthropicProvider(
        api_url="https://api.anthropic.com/v1",
        api_key=KEY,
        anthropic_version="2023-06-01",
    )

    response = _run(provider.generate_llm_response(_legacy_request(), _User()))
    assert (response.output, response.status, response.finish_reason) == ("hello", "completed", "end_turn")
    assert (response.input_tokens, response.output_tokens) == (10, 5)

    active_llm_jobs["job-real"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-real", _User())))
    finally:
        active_llm_jobs.pop("job-real", None)

    assert [json.loads(frame).get("output") for frame in frames] == ["hel", "lo", "hello"]
    final = json.loads(frames[-1])
    assert (final["status"], final["finish_reason"]) == ("completed", "end_turn")
    assert (final["input_tokens"], final["input_cached_tokens"], final["cache_write_tokens"], final["output_tokens"]) == (3, 1, 4, 2)
    assert [url for url, _body, _headers in requests] == [
        "https://api.anthropic.com/v1/messages",
        "https://api.anthropic.com/v1/messages",
    ]
    assert all("max_tokens" not in body for _url, body, _headers in requests)
    assert all(headers["authorization"] == f"Bearer {KEY}" for _url, _body, headers in requests)
    assert all(headers["anthropic-version"] == "2023-06-01" for _url, _body, headers in requests)


async def _noop(*_args, **_kwargs):
    return None


def _v2_generation_setup(monkeypatch, resolution, *, build=None):
    resolution_calls = []
    usage = []

    def fake_resolve(*args, **kwargs):
        resolution_calls.append((args, kwargs))
        return resolution

    monkeypatch.setattr(anthropic_text, "resolve_credentials", fake_resolve)
    if build is not None:
        monkeypatch.setattr(anthropic_text, "build_client", build)

    async def litellm_must_not_run(*_args, **_kwargs):
        raise AssertionError("Anthropic must not go through LiteLLM")

    monkeypatch.setattr(generation_module.generation_service._litellm, "chat_completion", litellm_must_not_run)
    monkeypatch.setattr(generation_module, "check_sufficient_credits", lambda *_a, **_k: None)
    monkeypatch.setattr(generation_module, "validate_model", lambda *_a, **_k: None)
    monkeypatch.setattr(generation_module, "augment_with_kb_context", _noop)
    monkeypatch.setattr(generation_module, "augment_with_skill_context", _noop)
    monkeypatch.setattr(
        generation_module,
        "_post_credit_usage",
        lambda _req, response, _user: usage.append(
            ("credit", response.input_tokens, response.input_cached_tokens, response.output_tokens)
        ),
    )
    monkeypatch.setattr(
        generation_module,
        "_post_byok_usage",
        lambda _req, response, _user: usage.append(
            ("byok", response.input_tokens, response.input_cached_tokens, response.output_tokens)
        ),
    )
    return resolution_calls, usage


def _v2_setup(monkeypatch, client, *, api_base=None, api_key=KEY, credential_name=None, uses_platform_credentials=None):
    if uses_platform_credentials is None:
        uses_platform_credentials = credential_name is None
    resolution = SimpleNamespace(
        kwargs={"api_key": api_key, **({"api_base": api_base} if api_base else {})},
        credential_name=credential_name,
        uses_platform_credentials=uses_platform_credentials,
    )
    built = {}

    def fake_build(api_key, base_url, timeout):
        built.update(api_key=api_key, base_url=base_url, timeout=timeout)
        return client

    resolution_calls, usage = _v2_generation_setup(monkeypatch, resolution, build=fake_build)
    return built, usage, resolution_calls


def _v2_request(**overrides):
    values = {"provider": "anthropic", "model": "claude-haiku-4-5-20251001", "input": "hi"}
    values.update(overrides)
    return LLMGenerationRequest(**values)


def test_v2_generate_uses_the_sdk_folds_cache_usage_and_records_usage(monkeypatch):
    client = _FakeClient(
        response=_message_response(
            text="hello",
            input_tokens=11,
            output_tokens=7,
            cache_read=3,
            cache_create=4,
        )
    )
    built, usage, resolution_calls = _v2_setup(monkeypatch, client)
    request = _v2_request(
        input=[{"role": "system", "content": "be brief"}, {"role": "user", "content": "hi"}],
        max_output_tokens=20,
        stop="END",
        seed=12345,
    )

    response = _run(generation_module.generation_service.generate(request, _User()))

    assert built == {"api_key": KEY, "base_url": None, "timeout": GENERATION_TIMEOUT_SECONDS}
    assert resolution_calls[0][0][:2] == ("anthropic", None)
    assert resolution_calls[0][1] == {"model": "claude-haiku-4-5-20251001", "capability": "text"}
    call = client.calls[0]
    assert call == {
        "model": "claude-haiku-4-5-20251001",
        "messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        "system": [{"type": "text", "text": "be brief"}],
        "max_tokens": 20,
        "stop_sequences": ["END"],
    }
    assert "seed" not in call and "temperature" not in call and "top_p" not in call
    assert "tools" not in call and "tool_choice" not in call and "output_format" not in call
    assert (response.output, response.status, response.finish_reason) == ("hello", "completed", "stop")
    assert (response.input_tokens, response.input_cached_tokens, response.output_tokens) == (18, 0, 7)
    assert response.credential_name is None
    assert usage == [("credit", 18, 0, 7), ("byok", 18, 0, 7)]


def test_v2_generate_resolves_byok_credentials_off_the_event_loop_path_and_attributes_usage(monkeypatch):
    client = _FakeClient(response=_message_response(text="hello"))
    built, usage, resolution_calls = _v2_setup(
        monkeypatch,
        client,
        api_base="https://proxy.example.com/v1",
        api_key=BYOK_KEY,
        credential_name="My Key",
    )
    request = _v2_request(credential_name="vault-name")

    response = _run(generation_module.generation_service.generate(request, _User()))

    assert built == {"api_key": BYOK_KEY, "base_url": "https://proxy.example.com/v1", "timeout": GENERATION_TIMEOUT_SECONDS}
    assert resolution_calls[0][0][:2] == ("anthropic", "vault-name")
    assert request.credential_name == "My Key"
    assert response.credential_name == "My Key"
    assert usage == [("credit", 10, 0, 5), ("byok", 10, 0, 5)]


def test_v2_byok_missing_key_is_refused_before_building_or_calling(monkeypatch):
    client = _FakeClient(response=_message_response())
    built, _usage, _resolution_calls = _v2_setup(
        monkeypatch,
        client,
        api_base="https://proxy.example.com/v1",
        api_key=None,
        credential_name="My Key",
        uses_platform_credentials=False,
    )

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(_v2_request(credential_name="vault-name"), _User()))

    assert error.value.status_code == 400
    assert error.value.detail == "BYOK credential 'vault-name' is missing an API key."
    assert built == {}
    assert client.calls == []


def test_v2_generate_maps_files_and_developer_roles_to_anthropic_blocks(monkeypatch):
    client = _FakeClient(response=_message_response(text="seen"))
    _v2_setup(monkeypatch, client)
    monkeypatch.setattr(generation_module, "file_to_base64", lambda value: value)
    image = "data:image/png;base64,AAAA"
    pdf = "data:application/pdf;base64,BBBB"
    request = _v2_request(
        input=[
            {"role": "developer", "content": "dev rules"},
            {"role": "user", "content": "look"},
        ],
        files=[image, pdf],
    )

    response = _run(generation_module.generation_service.generate(request, _User()))

    assert response.output == "seen"
    call = client.calls[0]
    assert call["system"] == [{"type": "text", "text": "dev rules"}]
    assert call["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "look"},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}},
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "BBBB"}},
            ],
        }
    ]


def test_v2_generate_json_schema_returns_tool_input_as_json(monkeypatch):
    content = [
        {"type": "text", "text": "prose is ignored"},
        {"type": "tool_use", "id": "tool-1", "name": "json_tool_call", "input": {"a": 1}},
    ]
    client = _FakeClient(response=_message_response(content=content, stop_reason="tool_use", input_tokens=4, output_tokens=2))
    _v2_setup(monkeypatch, client)
    schema = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]}
    request = _v2_request(model=TOOL_ONLY_MODEL, is_json_output=True, json_schema=schema)

    response = _run(generation_module.generation_service.generate(request, _User()))

    call = client.calls[0]
    assert call["tools"] == [
        {
            "name": "json_tool_call",
            "input_schema": schema,
        }
    ]
    assert call["tool_choice"] == {"type": "tool", "name": "json_tool_call"}
    assert "output_format" not in call
    assert response.output == '{"a": 1}'
    assert (response.status, response.finish_reason) == ("completed", "stop")
    assert (response.input_tokens, response.input_cached_tokens, response.output_tokens) == (4, 0, 2)


def test_v2_generate_json_object_adds_no_response_format_parameter(monkeypatch):
    client = _FakeClient(response=_message_response(text='{"a": 1}'))
    _v2_setup(monkeypatch, client)
    request = _v2_request(is_json_output=True, input="hi")

    response = _run(generation_module.generation_service.generate(request, _User()))

    call = client.calls[0]
    assert call["system"] == [{"type": "text", "text": "Return your response in valid JSON format."}]
    assert "tools" not in call and "tool_choice" not in call and "output_format" not in call
    assert response.output == '{"a": 1}'
    assert (response.status, response.finish_reason) == ("completed", "stop")


@pytest.mark.parametrize(
    "status,message,error_type,expected",
    [
        (401, f"invalid x-api-key {KEY}", "authentication_error", "invalid x-api-key [hidden]"),
        (429, "rate limit reached", "rate_limit_error", "rate limit reached"),
        (404, "model: nope", "not_found_error", "model: nope"),
        (529, "Overloaded", "overloaded_error", "Overloaded"),
    ],
)
def test_v2_generate_provider_failure_is_502_with_readable_message_and_single_call(
    monkeypatch, status, message, error_type, expected
):
    client = _FakeClient(error=_status_error(status, message, error_type))
    _v2_setup(monkeypatch, client)

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(_v2_request(), _User()))

    assert error.value.status_code == 502
    assert error.value.detail == (
        f"Provider 'anthropic' failed to complete the request for model 'claude-haiku-4-5-20251001'. {expected}"
    )
    assert KEY not in error.value.detail
    assert len(client.calls) == 1


def test_v2_generate_connection_failure_is_502_with_readable_message(monkeypatch):
    request = httpx2.Request("POST", "https://unreachable.invalid/v1/messages")
    error = anthropic.APIConnectionError(
        message=f"Connection to unreachable.invalid failed: connection refused {KEY}",
        request=request,
    )
    client = _FakeClient(error=error)
    _v2_setup(monkeypatch, client)

    with pytest.raises(HTTPException) as failure:
        _run(generation_module.generation_service.generate(_v2_request(), _User()))

    assert failure.value.status_code == 502
    assert "Connection to unreachable.invalid failed: connection refused [hidden]" in failure.value.detail
    assert KEY not in failure.value.detail


@pytest.mark.parametrize(
    "model,effort,expected",
    [
        (
            "claude-haiku-4-5-20251001",
            "bogus",
            "Unmapped reasoning effort: 'bogus'. Must be one of: 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'none'.",
        ),
        (
            "claude-sonnet-4-6",
            "bogus",
            "Invalid reasoning_effort: 'bogus'. Must be one of: 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'none'",
        ),
        (
            "claude-sonnet-4-6",
            "xhigh",
            "effort='xhigh' is not supported by this model. Got model: claude-sonnet-4-6",
        ),
        (
            "claude-opus-4-6",
            "xhigh",
            "effort='xhigh' is not supported by this model. Got model: claude-opus-4-6",
        ),
    ],
)
def test_v2_generate_invalid_reasoning_effort_fails_with_502(monkeypatch, model, effort, expected):
    client = _FakeClient(response=_message_response())
    _v2_setup(monkeypatch, client)

    with pytest.raises(HTTPException) as error:
        _run(
            generation_module.generation_service.generate(
                _v2_request(model=model, reasoning_effort=effort),
                _User(),
            )
        )

    assert error.value.status_code == 502
    assert expected in error.value.detail
    assert client.calls == []


@pytest.mark.parametrize(
    ("model", "api_model"),
    [
        ("claude-4.5-sonnet-20250929", "claude-sonnet-4-5-20250929"),
        ("claude-4.5-haiku-20251001", "claude-haiku-4-5-20251001"),
    ],
)
def test_v2_curated_platform_models_use_direct_api_ids_and_effort(monkeypatch, model, api_model):
    client = _FakeClient(response=_message_response(text="ok"))
    _v2_setup(monkeypatch, client)
    response = _run(
        generation_module.generation_service.generate(
            _v2_request(model=model, reasoning_effort="high"),
            _User(),
        )
    )
    assert response.output == "ok"
    call = client.calls[0]
    assert call["model"] == api_model
    assert call["thinking"] == {"type": "enabled", "budget_tokens": 4096}
    assert "output_config" not in call
    assert call["max_tokens"] == 8192

    client = _FakeClient(response=_message_response(text="ok"))
    _v2_setup(monkeypatch, client)
    response = _run(
        generation_module.generation_service.generate(
            _v2_request(model=model),
            _User(),
        )
    )
    assert response.output == "ok"
    assert client.calls[0]["max_tokens"] == 64000

    client = _FakeClient(response=_message_response())
    _v2_setup(monkeypatch, client)
    with pytest.raises(HTTPException) as error:
        _run(
            generation_module.generation_service.generate(
                _v2_request(model=model, reasoning_effort="bogus"),
                _User(),
            )
        )
    assert error.value.status_code == 502
    assert "Unmapped reasoning effort: 'bogus'" in error.value.detail
    assert client.calls == []


def test_v2_stream_emits_deltas_then_final_with_folded_usage_and_closes(monkeypatch):
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 11, "cache_read_input_tokens": 3, "cache_creation_input_tokens": 4, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "a"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "b"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 7, "input_tokens": None}},
        {"type": "message_stop"},
    ]
    client = _FakeClient(events=events)
    _built, usage, _calls = _v2_setup(monkeypatch, client)

    async def run():
        job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(stream=True),
            _User(),
        )
        return job_id, [json.loads(frame) async for frame in frames]

    job_id, frames = _run(run())

    assert [frame["output"] for frame in frames[:-1]] == ["a", "b"]
    final = frames[-1]
    assert final["output"] == "ab"
    assert (final["status"], final["finish_reason"]) == ("completed", "stop")
    assert (final["input_tokens"], final["input_cached_tokens"], final["output_tokens"]) == (18, 0, 7)
    assert client.calls[0]["stream"] is True
    assert client.calls[0]["max_tokens"] == 64000
    assert client.stream.closed
    assert client.exited == 1
    assert usage == [("credit", 18, 0, 7), ("byok", 18, 0, 7)]
    assert not generation_module.v2_job_manager.is_active(job_id)


def test_v2_stream_json_schema_drops_prose_and_streams_tool_input_json(monkeypatch):
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 2, "cache_creation_input_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "I will call the tool"}},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "tool-1", "name": "json_tool_call", "input": {}}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"a":'}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": " 1}"}},
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 3}},
        {"type": "message_stop"},
    ]
    client = _FakeClient(events=events)
    _v2_setup(monkeypatch, client)

    async def run():
        _job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(model=TOOL_ONLY_MODEL, stream=True, is_json_output=True, json_schema={"type": "object", "properties": {"a": {"type": "integer"}}}),
            _User(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    deltas = [frame["output"] for frame in frames[:-1]]
    assert deltas == ['{"a":', " 1}"]
    assert all("I will call the tool" not in delta for delta in deltas)
    final = frames[-1]
    assert final["output"] == '{"a": 1}'
    assert (final["status"], final["finish_reason"]) == ("completed", "stop")
    assert (final["input_tokens"], final["input_cached_tokens"], final["output_tokens"]) == (8, 0, 3)
    assert client.calls[0]["tools"][0]["name"] == "json_tool_call"
    assert "tool_choice" in client.calls[0]
    assert "output_format" not in client.calls[0]


def test_v2_stream_json_schema_releases_prose_when_no_tool_is_called(monkeypatch):
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 2, "output_tokens": 1}}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "hel"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "lo"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 2}},
        {"type": "message_stop"},
    ]
    client = _FakeClient(events=events)
    _v2_setup(monkeypatch, client)

    async def run():
        _job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(stream=True, is_json_output=True, json_schema={"type": "object"}),
            _User(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert [frame["output"] for frame in frames[:-1]] == ["hello"]
    assert frames[-1]["output"] == "hello"
    assert frames[-1]["finish_reason"] == "stop"


def test_v2_stream_that_ends_before_message_stop_is_an_error(monkeypatch):
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 2, "output_tokens": 1}}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "hel"}},
    ]
    client = _FakeClient(events=events)
    _built, usage, _calls = _v2_setup(monkeypatch, client)

    async def run():
        _job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(stream=True),
            _User(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert [frame["output"] for frame in frames[:-1]] == ["hel"]
    assert frames[-1]["error"].endswith("The answer ended before it was complete.")
    assert frames[-1].get("finish_reason") != "stop"
    assert usage == []
    assert client.stream.closed


def test_v2_stream_stop_closes_the_anthropic_stream_at_once(monkeypatch):
    events = [{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "a"}}] * 3
    client = _FakeClient(events=events)
    _v2_setup(monkeypatch, client)
    monkeypatch.setattr(generation_module.v2_job_manager, "is_active", lambda _job: False)

    async def run():
        _job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(stream=True),
            _User(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert frames[-1]["status"] == "cancelled"
    assert client.stream.closed
    assert client.exited == 1
    assert all(frame.get("output") != "a" for frame in frames[:-1])


def test_v2_stream_stop_is_seen_while_claude_is_still_thinking(monkeypatch):
    thinking = {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "hm"}}
    client = _FakeClient(events=[thinking] * 5)
    _v2_setup(monkeypatch, client)
    monkeypatch.setattr(generation_module.v2_job_manager, "is_active", lambda _job: False)

    async def run():
        _job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(stream=True),
            _User(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert frames[-1]["status"] == "cancelled"
    assert client.stream.consumed == 1
    assert client.stream.closed


@pytest.mark.parametrize(
    "data,expected",
    [
        (json.dumps({"type": "error", "error": {"type": "overloaded_error", "message": f"Overloaded {KEY}"}}), "Overloaded [hidden]"),
        ("not json", "The provider reported an error while answering."),
    ],
)
def test_error_sent_mid_answer_keeps_the_provider_message(data, expected):
    async def body():
        yield f"event: error\ndata: {data}\n\n".encode()

    def handler(request):
        return httpx2.Response(200, content=body(), headers={"content-type": "text/event-stream"}, request=request)

    async def run():
        client = build_client(KEY, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)))
        async with client:
            events = await client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=16,
                messages=[{"role": "user", "content": "hi"}],
                stream=True,
            )
            async for _event in events:
                pass

    with pytest.raises(anthropic.APIStatusError) as error:
        _run(run())

    assert readable_error(error.value, KEY) == expected


def test_v2_stream_failure_emits_an_error_chunk_without_the_key(monkeypatch):
    error = _status_error(429, f"rate limit reached {KEY}", "rate_limit_error")
    client = _FakeClient(events=[{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "a"}}, error])
    _v2_setup(monkeypatch, client)

    async def run():
        _job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(stream=True),
            _User(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert [frame["output"] for frame in frames[:-1]] == ["a"]
    final = frames[-1]
    assert final["done"] is True
    assert final["error"] == (
        "Provider 'anthropic' failed to complete the request for model '[hidden]'. "
        "rate limit reached [hidden]"
    )
    assert KEY not in final["error"]
    assert client.stream.closed
    assert client.exited == 1


def test_v2_generate_with_large_limit_reaches_the_real_sdk_endpoint(monkeypatch):
    captured = []

    def handler(request):
        captured.append((request, json.loads(request.content)))
        return httpx2.Response(200, json=_message_response(text="long answer"), request=request)

    client_http_kwargs = []

    def http_factory(**kwargs):
        client_http_kwargs.append(kwargs)
        return httpx2.AsyncClient(transport=httpx2.MockTransport(handler), **kwargs)

    resolution = SimpleNamespace(
        kwargs={"api_key": KEY, "api_base": "https://api.anthropic.com/v1"},
        credential_name=None,
        uses_platform_credentials=True,
    )
    _calls, _usage = _v2_generation_setup(monkeypatch, resolution)
    monkeypatch.setattr(anthropic_sdk, "DefaultAsyncHttpxClient", http_factory)

    response = _run(
        generation_module.generation_service.generate(
            _v2_request(model="claude-sonnet-5", max_output_tokens=128000),
            _User(),
        )
    )

    assert response.output == "long answer"
    assert (response.status, response.finish_reason) == ("completed", "stop")
    assert client_http_kwargs == [{"follow_redirects": False}]
    request, body = captured[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert body["max_tokens"] == 128000
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert request.headers["authorization"] == f"Bearer {KEY}"


def test_v2_real_sdk_streaming_parses_events_and_finalizes(monkeypatch):
    sse = (
        'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_1","type":"message","role":"assistant","model":"claude-haiku-4-5-20251001","content":[],"stop_reason":null,"stop_sequence":null,"usage":{"input_tokens":7,"output_tokens":1}}}\n\n'
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n'
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"hi"}}\n\n'
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n'
        'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn","stop_sequence":null},"usage":{"output_tokens":2}}\n\n'
        'event: message_stop\ndata: {"type":"message_stop"}\n\n'
    )

    def handler(request):
        return httpx2.Response(
            200,
            text=sse,
            headers={"content-type": "text/event-stream"},
            request=request,
        )

    resolution = SimpleNamespace(
        kwargs={"api_key": KEY, "api_base": "https://api.anthropic.com/v1"},
        credential_name=None,
        uses_platform_credentials=True,
    )
    _calls, _usage = _v2_generation_setup(monkeypatch, resolution)
    monkeypatch.setattr(
        anthropic_sdk,
        "DefaultAsyncHttpxClient",
        lambda **kwargs: httpx2.AsyncClient(transport=httpx2.MockTransport(handler), **kwargs),
    )

    async def run():
        _job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(stream=True),
            _User(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert [frame["output"] for frame in frames[:-1]] == ["hi"]
    final = frames[-1]
    assert final["output"] == "hi"
    assert (final["status"], final["finish_reason"]) == ("completed", "stop")
    assert (final["input_tokens"], final["input_cached_tokens"], final["output_tokens"]) == (7, 0, 2)


def test_v2_request_messages_map_roles_content_and_system_messages():
    assert anthropic_text._request_messages(
        [{"role": "system", "content": "sys"}, {"role": "developer", "content": "dev"}, {"role": "user", "content": "hi"}],
        "claude-haiku-4-5-20251001",
    ) == (
        [{"type": "text", "text": "sys"}, {"type": "text", "text": "dev"}],
        [{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
    )

    assert anthropic_text._request_messages(
        [
            {"role": "user", "content": "a"},
            {"role": "assistant", "content": "  yo  "},
            {"role": "model", "content": "b"},
        ],
        "claude-haiku-4-5-20251001",
    ) == (
        None,
        [
            {"role": "user", "content": [{"type": "text", "text": "a"}]},
            {"role": "assistant", "content": [{"type": "text", "text": "  yo"}, {"type": "text", "text": "b"}]},
        ],
    )

    assert anthropic_text._request_messages(
        [{"role": "user", "content": "a"}, {"role": "assistant", "content": "  b  "}, {"role": "user", "content": "c"}],
        "claude-haiku-4-5-20251001",
    )[1][1]["content"] == [{"type": "text", "text": "  b  "}]

    assert anthropic_text._request_messages(
        [{"role": "user", "content": "a"}, {"role": "assistant", "content": "  b  "}],
        "claude-haiku-4-5-20251001",
    )[1][1]["content"] == [{"type": "text", "text": "  b"}]

    assert anthropic_text._request_messages(
        [{"role": "user", "content": "   "}, {"role": "user", "content": ""}],
        "claude-haiku-4-5-20251001",
    ) == (
        None,
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "[System: Empty message content sanitised to satisfy protocol]"},
                    {"type": "text", "text": "[System: Empty message content sanitised to satisfy protocol]"},
                ],
            }
        ],
    )

    assert anthropic_text._request_messages(
        [{"role": "user", "content": "hi"}],
        "claude-haiku-4-5-20251001",
    )[0] is None


def test_v2_request_messages_map_images_documents_and_mid_conversation_system():
    content = [
        {"type": "text", "text": "hi"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        {"type": "image_url", "image_url": {"url": "https://img.example/x.png"}},
        {"type": "file", "file": {"file_data": "data:application/pdf;base64,BBBB", "filename": "x.pdf", "format": "application/pdf"}},
        {"type": "file", "file": {"file_data": "CCCC", "format": "text/plain"}},
    ]
    assert anthropic_text._request_messages(
        [{"role": "user", "content": content}],
        "claude-haiku-4-5-20251001",
    )[1] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "hi"},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}},
                {"type": "image", "source": {"type": "url", "url": "https://img.example/x.png"}},
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "BBBB"}},
                {"type": "document", "source": {"type": "base64", "media_type": "text/plain", "data": "CCCC"}},
            ],
        }
    ]

    operator_note = (
        "Operator note (not from the user): the following was originally a mid-conversation "
        "system-role reminder."
    )
    unsupported = anthropic_text._request_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "a"},
            {"role": "system", "content": "note"},
            {"role": "assistant", "content": "b"},
        ],
        "claude-haiku-4-5-20251001",
    )
    assert unsupported == (
        [{"type": "text", "text": "sys"}],
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "a"},
                    {"type": "text", "text": operator_note},
                    {"type": "text", "text": "note"},
                ],
            },
            {"role": "assistant", "content": [{"type": "text", "text": "b"}]},
        ],
    )

    supported = anthropic_text._request_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "a"},
            {"role": "system", "content": "note"},
            {"role": "assistant", "content": "b"},
            {"role": "system", "content": "mid-assistant"},
            {"role": "assistant", "content": "c"},
            {"role": "system", "content": "end"},
        ],
        "claude-sonnet-5",
    )
    assert supported == (
        [{"type": "text", "text": "sys"}],
        [
            {"role": "user", "content": [{"type": "text", "text": "a"}]},
            {"role": "system", "content": [{"type": "text", "text": "note"}]},
            {"role": "assistant", "content": [{"type": "text", "text": "b"}]},
            {"role": "user", "content": [{"type": "text", "text": operator_note}, {"type": "text", "text": "mid-assistant"}]},
            {"role": "assistant", "content": [{"type": "text", "text": "c"}]},
            {"role": "user", "content": [{"type": "text", "text": operator_note}, {"type": "text", "text": "end"}]},
        ],
    )


def _params_for(model: str, messages: list[dict], response_format: dict | None = None, **overrides):
    request = _v2_request(model=model, **overrides)
    return anthropic_text.request_params(request, messages, response_format)


def test_v2_request_params_default_and_explicit_max_tokens():
    assert _params_for("claude-haiku-4-5-20251001", [{"role": "user", "content": "hi"}])["max_tokens"] == 64000
    assert _params_for("claude-sonnet-4-6", [{"role": "user", "content": "hi"}])["max_tokens"] == 128000
    assert _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        max_output_tokens=0,
    )["max_tokens"] == 64000
    assert _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        max_output_tokens=50,
    )["max_tokens"] == 50
    assert _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        reasoning_effort="low",
    )["max_tokens"] == 5120
    fitted_down = _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        reasoning_effort="high",
        max_output_tokens=50,
    )
    assert fitted_down["max_tokens"] == 50
    assert "thinking" not in fitted_down
    fitted = _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        reasoning_effort="high",
        max_output_tokens=2000,
    )
    assert fitted["max_tokens"] == 2000
    assert fitted["thinking"] == {"type": "enabled", "budget_tokens": 1999}


@pytest.mark.parametrize(
    "model,effort,expected_thinking,expected_output_config,expected_max",
    [
        (
            "claude-haiku-4-5-20251001",
            "low",
            {"type": "enabled", "budget_tokens": 1024},
            None,
            5120,
        ),
        (
            "claude-haiku-4-5-20251001",
            "medium",
            {"type": "enabled", "budget_tokens": 2048},
            None,
            6144,
        ),
        (
            "claude-haiku-4-5-20251001",
            "high",
            {"type": "enabled", "budget_tokens": 4096},
            None,
            8192,
        ),
        (
            "claude-haiku-4-5-20251001",
            "xhigh",
            {"type": "enabled", "budget_tokens": 8192},
            None,
            12288,
        ),
        (
            "claude-haiku-4-5-20251001",
            "max",
            {"type": "enabled", "budget_tokens": 16384},
            None,
            20480,
        ),
        (
            "claude-sonnet-4-6",
            "minimal",
            {"type": "adaptive", "display": "summarized"},
            {"effort": "low"},
            128000,
        ),
        (
            "claude-sonnet-5",
            "xhigh",
            {"type": "adaptive", "display": "summarized"},
            {"effort": "xhigh"},
            128000,
        ),
        (
            "claude-sonnet-4-6",
            "max",
            {"type": "adaptive", "display": "summarized"},
            {"effort": "max"},
            128000,
        ),
        ("claude-sonnet-4-6", "none", None, None, 128000),
        ("claude-sonnet-5", "none", {"type": "disabled"}, None, 128000),
        ("claude-sonnet-5-5", "none", {"type": "between_tools"}, None, 128000),
        ("claude-sonnet-5-6", "none", {"type": "between_tools"}, None, 128000),
        ("claude-haiku-4-5-20251001", "none", None, None, 64000),
        (None, None, None, None, 64000),
    ],
)
def test_v2_request_params_reasoning_effort_matrix(model, effort, expected_thinking, expected_output_config, expected_max):
    chosen_model = model or "claude-haiku-4-5-20251001"
    params = _params_for(
        chosen_model,
        [{"role": "user", "content": "hi"}],
        reasoning_effort=effort,
    )
    assert params.get("thinking") == expected_thinking
    assert params.get("output_config") == expected_output_config
    assert params["max_tokens"] == expected_max


def test_v2_request_params_schema_forced_or_unforced_tool():
    schema_format = {
        "type": "json_schema",
        "json_schema": {
            "name": "response",
            "schema": {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]},
        },
    }
    forced = _params_for(TOOL_ONLY_MODEL, [{"role": "user", "content": "hi"}], schema_format)
    assert forced["tools"] == [
        {
            "name": "json_tool_call",
            "input_schema": {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]},
        }
    ]
    assert forced["tool_choice"] == {"type": "tool", "name": "json_tool_call"}
    assert "output_format" not in forced

    open_schema = {"type": "json_schema", "json_schema": {"name": "response", "schema": {"type": "object"}}}
    thinking_by_default = _params_for("claude-sonnet-5", [{"role": "user", "content": "hi"}], open_schema)
    assert "tool_choice" not in thinking_by_default
    assert thinking_by_default["tools"][0]["description"] == (
        "When you are ready to answer, call this tool with your final answer as its input. Do not reply in plain text."
    )

    open_object = _params_for("claude-haiku-4-5-20251001", [{"role": "user", "content": "hi"}], open_schema)
    assert open_object["tool_choice"] == {"type": "tool", "name": "json_tool_call"}
    assert "output_config" not in open_object

    no_schema = _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        {"type": "json_schema", "json_schema": {"name": "response", "schema": None}},
    )
    assert no_schema["tools"][0]["input_schema"] == {"type": "object", "additionalProperties": True, "properties": {}}
    assert no_schema["tool_choice"] == {"type": "tool", "name": "json_tool_call"}

    json_object = _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        {"type": "json_object"},
    )
    assert "tools" not in json_object and "tool_choice" not in json_object and "output_format" not in json_object


@pytest.mark.parametrize(
    "model,effort",
    [
        ("claude-haiku-4-5-20251001", None),
        ("claude-sonnet-4-6", "low"),
        ("claude-sonnet-5", None),
        ("claude-sonnet-5-5", "high"),
        ("claude-opus-4-7", None),
    ],
)
def test_v2_request_params_schema_is_enforced_by_the_api_on_supporting_models(model, effort):
    schema = {
        "type": "object",
        "properties": {"a": {"type": "integer", "minimum": 1}},
        "required": ["a"],
    }
    params = _params_for(
        model,
        [{"role": "user", "content": "hi"}],
        {"type": "json_schema", "json_schema": {"name": "response", "schema": schema}},
        reasoning_effort=effort,
    )

    native = params["output_config"]["format"]
    assert native["type"] == "json_schema"
    assert native["schema"]["additionalProperties"] is False
    assert native["schema"]["required"] == ["a"]
    assert "minimum" not in native["schema"]["properties"]["a"]
    assert "tools" not in params and "tool_choice" not in params
    if effort:
        assert params["output_config"]["effort"] == effort


def test_v2_stream_native_json_schema_streams_text_as_it_arrives(monkeypatch):
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 2, "output_tokens": 1}}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": '{"a":'}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": " 1}"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 2}},
        {"type": "message_stop"},
    ]
    client = _FakeClient(events=events)
    _v2_setup(monkeypatch, client)
    schema = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]}

    async def run():
        _job_id, frames = await generation_module.generation_service.start_streaming(
            _v2_request(stream=True, is_json_output=True, json_schema=schema),
            _User(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert [frame["output"] for frame in frames[:-1]] == ['{"a":', " 1}"]
    assert frames[-1]["output"] == '{"a": 1}'
    assert client.calls[0]["output_config"]["format"]["type"] == "json_schema"
    assert "tools" not in client.calls[0]


def test_v2_request_params_stop_and_ignored_fields():
    params = _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        stop="END",
        seed=42,
    )
    assert params["stop_sequences"] == ["END"]
    assert "seed" not in params and "temperature" not in params and "top_p" not in params

    params = _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        stop=["END", " "],
    )
    assert params["stop_sequences"] == ["END", " "]

    params = _params_for(
        "claude-haiku-4-5-20251001",
        [{"role": "user", "content": "hi"}],
        stop=[],
    )
    assert "stop_sequences" not in params


def test_v2_response_output_finish_reasons_and_usage_folding():
    schema_format = {"type": "json_schema"}
    json_tool = {"type": "tool_use", "id": "tool-1", "name": "json_tool_call", "input": {"a": 1}}
    other_tool = {"type": "tool_use", "id": "tool-2", "name": "other", "input": {}}

    assert anthropic_text._response_output({"content": [json_tool], "stop_reason": "tool_use"}, schema_format) == (
        '{"a": 1}',
        "stop",
    )
    assert anthropic_text._response_output(
        {"content": [{"type": "text", "text": "prose"}, json_tool, other_tool], "stop_reason": "tool_use"},
        schema_format,
    ) == ('{"a": 1}', "tool_calls")
    assert anthropic_text._response_output(
        {"content": [{"type": "text", "text": "no tool"}], "stop_reason": "end_turn"},
        schema_format,
    ) == ("no tool", "stop")

    for stop_reason, finish_reason in {
        "end_turn": "stop",
        "stop_sequence": "stop",
        "max_tokens": "length",
        "pause_turn": "length",
        "compaction": "length",
        "model_context_window_exceeded": "length",
        "tool_use": "tool_calls",
        "refusal": "content_filter",
        "unknown": "stop",
        None: "stop",
    }.items():
        output, mapped = anthropic_text._response_output({"content": [], "stop_reason": stop_reason}, None)
        assert output == "" and mapped == finish_reason

    final = anthropic_text._final(
        {
            "content": [],
            "stop_reason": "end_turn",
            "usage": {
                "input_tokens": 11,
                "cache_creation_input_tokens": 4,
                "cache_read_input_tokens": 3,
                "output_tokens": 7,
            },
        },
        None,
    )
    assert (final.input_tokens, final.output_tokens, final.input_cached_tokens) == (18, 7, 0)
