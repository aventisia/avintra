"""OpenAI adapter: both text routes and both embedding routes go through the official OpenAI library.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_openai_sdk_adapter.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import openai
import pytest
from fastapi import HTTPException

import app.features.litellm.embeddings.embedding_service as embedding_module
import app.features.litellm.embeddings.openai_embeddings as openai_embeddings
import app.features.litellm.text_generation.generation_service as generation_module
import app.features.litellm.text_generation.openai_text as openai_text
import app.features.llm_providers.llm_providers_openai as legacy_module
import app.features.llm_providers.openai_sdk as openai_sdk
from app.core.config import settings
from app.features.litellm.core.schemas import EmbeddingRequest, LLMGenerationRequest, LLMGenerationResponse
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.llm_providers.openai_sdk import (
    EMBEDDING_TIMEOUT_SECONDS,
    GENERATION_TIMEOUT_SECONDS,
    build_client,
    finish_reason_of,
    prompt_cache_params,
    readable_error,
)

KEY = "sk-test-secret-key-1234567890"  # gitleaks:allow


class _Dumpable:
    def __init__(self, data: dict):
        self._data = data

    def model_dump(self, **_kwargs):
        return self._data


class _FakeStream:
    def __init__(self, events):
        self._events = events
        self.closed = False

    def __aiter__(self):
        async def run():
            for event in self._events:
                yield event

        return run()

    async def close(self):
        self.closed = True


class _FakeClient:
    def __init__(
        self,
        *,
        response=None,
        events=None,
        error=None,
        embeddings=None,
        reject_cache_hint=False,
        reject_cache_retention=False,
        base_url="https://api.openai.com/v1",
    ):
        self.calls: list[dict] = []
        self._response, self._events, self._error, self._embeddings = response, events, error, embeddings
        self._reject_cache_hint = reject_cache_hint
        self._reject_cache_retention = reject_cache_retention
        self.base_url = base_url
        self.stream = None
        self.responses = SimpleNamespace(create=self._create_response)
        self.embeddings = SimpleNamespace(create=self._create_embeddings)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def _create_response(self, **kwargs):
        self.calls.append(kwargs)
        if self._reject_cache_hint and "prompt_cache_key" in kwargs:
            raise _status_error(400, "Unsupported parameter: prompt_cache_key")
        if self._reject_cache_retention and "prompt_cache_retention" in kwargs:
            raise _status_error(400, "Invalid parameter: prompt_cache_retention is not supported for this model.")
        if self._error:
            raise self._error
        if kwargs.get("stream"):
            self.stream = _FakeStream(self._events)
            return self.stream
        return _Dumpable(self._response)

    async def _create_embeddings(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return self._embeddings


def _status_error(status: int, message: str) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    body = {"error": {"message": message, "type": "invalid_request_error"}}
    response = httpx.Response(status, json=body, request=request)
    return openai.APIStatusError(message, response=response, body=body)


def _response_dict(text="hello", status="completed", reason=None, input_tokens=11, output_tokens=7):
    return {
        "status": status,
        "incomplete_details": {"reason": reason} if reason else None,
        "created_at": 1_700_000_000.0,
        "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
        "usage": {
            "input_tokens": input_tokens,
            "input_tokens_details": {"cached_tokens": 3},
            "output_tokens": output_tokens,
            "output_tokens_details": {"reasoning_tokens": 2},
        },
    }


class _User:
    user_id = "user-1"
    access_token = "jwt"
    space_id = "space-1"
    env_type = "dev"
    tenant_id = "tenant-1"
    username = "u"


@pytest.fixture(autouse=True)
def _clear_learned_cache_rejections(monkeypatch):
    monkeypatch.setattr(openai_sdk, "_UNSUPPORTED_CACHE_PARAMS", {})


def _user(tenant: str = "tenant-1", space: str = "space-1") -> _User:
    user = _User()
    user.tenant_id = tenant
    user.space_id = space
    return user


def _run(coro):
    return asyncio.run(coro)


def test_client_has_no_retries_and_keeps_the_timeout_and_custom_url():
    client = build_client(KEY, "https://proxy.example.com/v1/", GENERATION_TIMEOUT_SECONDS)
    assert client.max_retries == 0
    assert client.timeout == GENERATION_TIMEOUT_SECONDS
    assert str(client.base_url).rstrip("/") == "https://proxy.example.com/v1"
    assert build_client(KEY, None, EMBEDDING_TIMEOUT_SECONDS).timeout == EMBEDDING_TIMEOUT_SECONDS


def test_client_ignores_platform_org_project_and_base_url_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_ORG_ID", "org-platform")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-platform")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://env.example.com/v1")

    client = build_client(KEY, "https://customer.example.com/v1", GENERATION_TIMEOUT_SECONDS)
    headers = client.auth_headers | client.default_headers

    assert "OpenAI-Organization" not in {k for k, v in headers.items() if isinstance(v, str)}
    assert "OpenAI-Project" not in {k for k, v in headers.items() if isinstance(v, str)}
    assert str(build_client(KEY, None, 1.0).base_url).startswith(settings.OPENAI_API_URL.rstrip("/"))


def test_error_message_is_the_provider_message_and_never_carries_the_key():
    assert readable_error(_status_error(401, "Incorrect API key provided."), KEY) == "Incorrect API key provided."
    assert KEY not in readable_error(_status_error(401, f"bad key {KEY}"), KEY)


def test_finish_reason_maps_incomplete_responses():
    assert finish_reason_of(_response_dict()) == "stop"
    assert finish_reason_of(_response_dict(status="incomplete", reason="max_output_tokens")) == "length"
    assert finish_reason_of(_response_dict(status="incomplete", reason="content_filter")) == "content_filter"


def test_prompt_cache_key_is_stable_and_scoped_to_tenant_space_and_identity():
    params = prompt_cache_params("tenant-a", "space-1", "Agent", "agent-1")

    assert params["prompt_cache_retention"] == "24h"
    assert len(params["prompt_cache_key"]) <= 64
    assert params["prompt_cache_key"] == prompt_cache_params("tenant-a", "space-1", "Agent", "agent-1")["prompt_cache_key"]
    assert params["prompt_cache_key"] != prompt_cache_params("tenant-b", "space-1", "Agent", "agent-1")["prompt_cache_key"]
    assert params["prompt_cache_key"] != prompt_cache_params("tenant-a", "space-2", "Agent", "agent-1")["prompt_cache_key"]
    assert params["prompt_cache_key"] != prompt_cache_params("tenant-a", "space-1", "Agent", "agent-2")["prompt_cache_key"]

    fallback = prompt_cache_params("tenant-a", None, "Agent", "")
    assert fallback["prompt_cache_key"] == prompt_cache_params("tenant-a", None, "LandingChat", "")["prompt_cache_key"]
    assert fallback["prompt_cache_key"] != prompt_cache_params("tenant-b", None, "Agent", "")["prompt_cache_key"]


# Legacy route (/llm/generate)


def _legacy_provider(monkeypatch, client):
    monkeypatch.setattr(legacy_module, "build_client", lambda *_a, **_k: client)
    monkeypatch.setattr(legacy_module, "agent_has_fixed_credits", lambda *_a: False)
    posted = []
    monkeypatch.setattr(legacy_module.CreditManagerService, "has_sufficient_credits", lambda *_a, **_k: True)
    monkeypatch.setattr(legacy_module.CreditManagerService, "post_credit_usage", lambda _s, **kw: posted.append(kw["request"]))
    return legacy_module.OpenAIProvider(api_url="https://api.openai.com/v1", api_key=KEY), posted


def _legacy_request(**overrides):
    return LLMRequest(provider="openai", model="gpt-5-mini", input="hi", **overrides)


def _stream_event(payload):
    return SimpleNamespace(model_dump=lambda **_: payload)


def _tool_request(**overrides):
    return _legacy_request(
        stream=True,
        tool_config=[{"tool": "outlook", "actions": [{"action": "send_email", "approval": "auto"}]}],
        **overrides,
    )


def _tool_call(call_id="call-1"):
    return {"type": "function_call", "name": "outlook_send_email", "arguments": '{"subject": "Welcome"}', "call_id": call_id}


def _fake_tool_executor(monkeypatch, calls):
    async def execute_tool(tool_name, arguments, user, llm_request):
        calls.append((tool_name, arguments))
        return {"success": True}

    monkeypatch.setattr(legacy_module.ToolExecutionService, "execute_tool", staticmethod(execute_tool))


def test_legacy_generate_sends_a_responses_request_and_records_all_token_kinds(monkeypatch):
    client = _FakeClient(response=_response_dict())
    provider, posted = _legacy_provider(monkeypatch, client)

    response = _run(provider.generate_llm_response(_legacy_request(json_schema={"type": "object"}, max_output_tokens=50), _User()))

    call = client.calls[0]
    assert call["model"] == "gpt-5-mini" and call["store"] is False and "stream" not in call
    assert call["max_output_tokens"] == 50
    assert call["text"]["format"]["type"] == "json_schema" and call["text"]["format"]["strict"] is True
    assert call["prompt_cache_key"] == prompt_cache_params(_User.tenant_id, _User.space_id)["prompt_cache_key"]
    assert call["prompt_cache_retention"] == "24h"
    assert (response.output, response.status) == ("hello", "completed")
    assert (response.input_tokens, response.input_cached_tokens, response.output_tokens, response.output_reasoning_tokens) == (11, 3, 7, 2)
    assert {entry["ServiceType"] for entry in posted[0]} == {"Gpt5MiniInput", "Gpt5MiniCached", "Gpt5MiniOutput"}


def test_legacy_generate_failure_is_a_failed_response_without_the_key(monkeypatch):
    client = _FakeClient(error=_status_error(401, f"Incorrect API key provided: {KEY}"))
    provider, _ = _legacy_provider(monkeypatch, client)

    response = _run(provider.generate_llm_response(_legacy_request(), _User()))

    assert response.status == "failed" and response.finish_reason == "error"
    assert "Incorrect API key" in response.error and KEY not in response.error
    assert len(client.calls) == 1


def test_legacy_generate_falls_back_without_cache_hint_when_rejected(monkeypatch):
    client = _FakeClient(response=_response_dict(), reject_cache_hint=True)
    provider, _ = _legacy_provider(monkeypatch, client)

    response = _run(provider.generate_llm_response(_legacy_request(), _User()))

    assert (response.output, response.status) == ("hello", "completed")
    assert len(client.calls) == 2
    assert "prompt_cache_key" in client.calls[0]
    assert not any(key.startswith("prompt_cache") for key in client.calls[1])


def test_rejected_retention_keeps_the_cache_key(monkeypatch):
    client = _FakeClient(response=_response_dict(), reject_cache_retention=True)
    _v2_setup(monkeypatch, client)

    response = _run(generation_module.generation_service.generate(
        LLMGenerationRequest(provider="openai", model="gpt-4o", input="hi"), _User()))

    assert (response.output, response.status) == ("hello", "completed")
    assert len(client.calls) == 2
    assert client.calls[0]["prompt_cache_retention"] == "24h"
    assert "prompt_cache_key" in client.calls[1]
    assert "prompt_cache_retention" not in client.calls[1]


def test_unsupported_cache_hints_are_skipped_for_the_same_model_and_endpoint(monkeypatch):
    client = _FakeClient(response=_response_dict(), reject_cache_hint=True)
    provider, _ = _legacy_provider(monkeypatch, client)

    _run(provider.generate_llm_response(_legacy_request(), _User()))
    _run(provider.generate_llm_response(_legacy_request(), _User()))
    client._reject_cache_hint = False
    _run(provider.generate_llm_response(LLMRequest(provider="openai", model="gpt-4o", input="hi"), _User()))

    assert len(client.calls) == 4
    assert "prompt_cache_key" in client.calls[0]
    assert not any(key.startswith("prompt_cache") for key in client.calls[1])
    assert not any(key.startswith("prompt_cache") for key in client.calls[2])
    assert "prompt_cache_key" in client.calls[3]


def test_failed_fallback_does_not_remember_rejection(monkeypatch):
    client = _FakeClient(error=_status_error(400, "Unsupported parameter: prompt_cache_key"))
    provider, _ = _legacy_provider(monkeypatch, client)

    response = _run(provider.generate_llm_response(_legacy_request(), _User()))

    assert response.status == "failed" and len(client.calls) == 2
    assert not openai_sdk._UNSUPPORTED_CACHE_PARAMS
    client._error = None
    client._response = _response_dict()
    response = _run(provider.generate_llm_response(_legacy_request(), _User()))
    assert response.status == "completed" and "prompt_cache_key" in client.calls[-1]


def test_non_cache_400_is_not_retried(monkeypatch):
    message = "This model's maximum context length is 128000 tokens."
    legacy_client = _FakeClient(error=_status_error(400, message))
    provider, _ = _legacy_provider(monkeypatch, legacy_client)

    response = _run(provider.generate_llm_response(_legacy_request(), _User()))

    assert response.status == "failed" and len(legacy_client.calls) == 1
    assert "prompt_cache_key" in legacy_client.calls[0]

    v2_client = _FakeClient(error=_status_error(400, message))
    _v2_setup(monkeypatch, v2_client)
    with pytest.raises(HTTPException):
        _run(generation_module.generation_service.generate(
            LLMGenerationRequest(provider="openai", model="gpt-4o", input="hi"), _User()))
    assert len(v2_client.calls) == 1


def test_both_openai_routes_use_different_cache_keys_for_two_tenants(monkeypatch):
    legacy_client = _FakeClient(response=_response_dict())
    provider, _ = _legacy_provider(monkeypatch, legacy_client)
    legacy_request = _legacy_request(ref_type="Agent", ref_id="agent-1")
    _run(provider.generate_llm_response(legacy_request, _user(tenant="tenant-a")))
    _run(provider.generate_llm_response(legacy_request, _user(tenant="tenant-b")))

    assert legacy_client.calls[0]["prompt_cache_key"] != legacy_client.calls[1]["prompt_cache_key"]

    v2_client = _FakeClient(response=_response_dict())
    _v2_setup(monkeypatch, v2_client)
    v2_request = LLMGenerationRequest(provider="openai", model="gpt-4o", input="hi", ref_type="Agent", ref_id="agent-1")
    _run(generation_module.generation_service.generate(v2_request, _user(tenant="tenant-a")))
    _run(generation_module.generation_service.generate(v2_request, _user(tenant="tenant-b")))

    assert v2_client.calls[0]["prompt_cache_key"] != v2_client.calls[1]["prompt_cache_key"]


def test_legacy_stream_falls_back_without_cache_hint_and_records_cached_tokens(monkeypatch):
    done = _response_dict(text="ab")
    events = [
        SimpleNamespace(model_dump=lambda **_: {"type": "response.output_text.delta", "delta": "a"}),
        SimpleNamespace(model_dump=lambda **_: {"type": "response.output_text.delta", "delta": "b"}),
        SimpleNamespace(model_dump=lambda **_: {"type": "response.completed", "response": done}),
    ]
    client = _FakeClient(events=events, reject_cache_hint=True)
    provider, _ = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    assert [json.loads(f).get("output") for f in frames] == ["a", "b", "ab"]
    assert json.loads(frames[-1])["input_cached_tokens"] == 3
    assert len(client.calls) == 2
    assert client.calls[0]["stream"] is True and "prompt_cache_key" in client.calls[0]
    assert client.calls[1]["stream"] is True
    assert not any(key.startswith("prompt_cache") for key in client.calls[1])


def test_legacy_stream_yields_deltas_then_the_final_response_and_stops_on_cancel(monkeypatch):
    done = _response_dict(text="ab")
    events = [
        SimpleNamespace(model_dump=lambda **_: {"type": "response.output_text.delta", "delta": "a"}),
        SimpleNamespace(model_dump=lambda **_: {"type": "response.output_text.delta", "delta": "b"}),
        SimpleNamespace(model_dump=lambda **_: {"type": "response.completed", "response": done}),
    ]
    client = _FakeClient(events=events)
    provider, _ = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    assert client.calls[0]["stream"] is True
    assert client.calls[0]["prompt_cache_key"] == prompt_cache_params(_User.tenant_id, _User.space_id)["prompt_cache_key"]
    assert [json.loads(f).get("output") for f in frames] == ["a", "b", "ab"]
    assert json.loads(frames[-1])["status"] == "completed"
    assert json.loads(frames[-1])["input_cached_tokens"] == 3

    client = _FakeClient(events=events)
    provider, _ = _legacy_provider(monkeypatch, client)
    cancelled = _run(_collect(provider.stream_llm_response(_legacy_request(stream=True), "job-gone", _User())))
    assert cancelled == [] and client.stream.closed


def test_legacy_stream_runs_tools_and_matches_non_streaming_reply_and_credits(monkeypatch):
    done = _response_dict(text="Sending it")
    done["output"].insert(0, _tool_call())
    calls = []
    _fake_tool_executor(monkeypatch, calls)
    request = _tool_request(is_chat_agent=True)
    active_llm_jobs["job-1"] = object()
    try:
        streaming_client = _FakeClient(events=[
            _stream_event({"type": "response.output_text.delta", "delta": "Sending it"}),
            _stream_event({"type": "response.completed", "response": done}),
        ])
        provider, streaming_credits = _legacy_provider(monkeypatch, streaming_client)
        frames = _run(_collect(provider.stream_llm_response(request, "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    non_streaming_client = _FakeClient(response=done)
    provider, non_streaming_credits = _legacy_provider(monkeypatch, non_streaming_client)
    non_streaming = _run(provider.generate_llm_response(request.model_copy(update={"stream": False}), _User()))

    final = json.loads(frames[-1])
    assert streaming_client.calls[0]["stream"] is True and "tools" in streaming_client.calls[0]
    assert non_streaming_client.calls[0].get("stream") is not True and "tools" in non_streaming_client.calls[0]
    assert final["output"] == non_streaming.output.model_dump(mode="json")
    assert non_streaming.output.tools == [{"type": "function_call_output", "call_id": "call-1", "output": {"success": True}}]
    assert [json.loads(f)["output"] for f in frames[:-1]] == ["Sending it"]
    assert (final["input_tokens"], final["input_cached_tokens"], final["output_tokens"], final["output_reasoning_tokens"]) == (11, 3, 7, 2)
    assert len(streaming_credits) == 1 and streaming_credits[0] == non_streaming_credits[0]
    assert calls == [("outlook_send_email", {"subject": "Welcome"})] * 2


def test_legacy_stream_stopped_before_tool_runs_skips_the_tool(monkeypatch):
    calls = []
    _fake_tool_executor(monkeypatch, calls)
    done = _response_dict(text="Sending it")
    done["output"].insert(0, _tool_call())
    client = _FakeClient(events=[
        _stream_event({"type": "response.output_text.delta", "delta": "Sending it"}),
        _stream_event({"type": "response.completed", "response": done}),
    ])
    provider, _ = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        async def run():
            stream = provider.stream_llm_response(_tool_request(is_chat_agent=True), "job-1", _User())
            first = await stream.__anext__()
            active_llm_jobs.pop("job-1")
            return first, [frame async for frame in stream]

        first, rest = _run(run())
    finally:
        active_llm_jobs.pop("job-1", None)

    assert json.loads(first)["output"] == "Sending it"
    assert rest == [] and calls == [] and client.stream.closed


def test_legacy_stream_stopped_during_a_tool_skips_the_next_tool(monkeypatch):
    calls = []

    async def execute_tool(tool_name, arguments, user, llm_request):
        calls.append(tool_name)
        active_llm_jobs.pop("job-1", None)
        return {"success": True}

    monkeypatch.setattr(legacy_module.ToolExecutionService, "execute_tool", staticmethod(execute_tool))
    done = _response_dict(text="Sending")
    done["output"] = [_tool_call("call-1"), _tool_call("call-2"), *done["output"]]
    client = _FakeClient(events=[_stream_event({"type": "response.completed", "response": done})])
    provider, _ = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_tool_request(is_chat_agent=True), "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    assert calls == ["outlook_send_email"]
    assert frames == [] and client.stream.closed


def test_legacy_stream_bad_tool_arguments_end_with_a_failed_response(monkeypatch):
    done = _response_dict(text="Sending it")
    done["output"].insert(0, {
        "type": "function_call",
        "name": "outlook_send_email",
        "arguments": '{"subject": "Wel',
        "call_id": "call-1",
    })
    client = _FakeClient(events=[
        _stream_event({"type": "response.output_text.delta", "delta": "Sending it"}),
        _stream_event({"type": "response.completed", "response": done}),
    ])
    provider, posted = _legacy_provider(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(_tool_request(is_chat_agent=True), "job-1", _User())))
    finally:
        active_llm_jobs.pop("job-1", None)

    final = json.loads(frames[-1])
    assert [json.loads(f)["output"] for f in frames[:-1]] == ["Sending it"]
    assert final["status"] == "failed" and final["finish_reason"] == "error"
    assert final["error"] and posted == []


async def _collect(generator):
    return [item async for item in generator]


def test_legacy_embeddings_use_the_library_and_report_total_tokens(monkeypatch):
    embeddings = _Dumpable({"data": [{"embedding": [0.1, 0.2]}], "usage": {"total_tokens": 4}})
    client = _FakeClient(embeddings=embeddings)
    provider, posted = _legacy_provider(monkeypatch, client)

    response = _run(provider.generate_embeddings(
        SimpleNamespace(provider="openai", model="text-embedding-3-small", input="hi", encoding_format="float", dimensions=256,
                        credential_name=None, reference_type="", reference_id="", reference_name="", action=""),
        _User(),
    ))

    assert client.calls[0] == {"model": "text-embedding-3-small", "input": "hi", "encoding_format": "float", "dimensions": 256}
    assert response.embeddings == [[0.1, 0.2]] and response.input_tokens == 4 and response.status == "completed"


# v2 route (/v2/llm/generate and /v2/embeddings)


def _v2_setup(monkeypatch, client, api_base=None):
    resolution = SimpleNamespace(kwargs={"api_key": KEY, **({"api_base": api_base} if api_base else {})}, credential_name="My Key" if api_base else None)
    built = {}

    def fake_build(api_key, base_url, timeout):
        built.update(api_key=api_key, base_url=base_url, timeout=timeout)
        return client

    monkeypatch.setattr(openai_text, "resolve_credentials", lambda *_a, **_k: resolution)
    monkeypatch.setattr(openai_embeddings, "resolve_credentials", lambda *_a, **_k: resolution)
    monkeypatch.setattr(openai_text, "build_client", fake_build)
    monkeypatch.setattr(openai_embeddings, "build_client", fake_build)

    async def litellm_must_not_run(*_a, **_k):
        raise AssertionError("OpenAI must not go through LiteLLM")

    monkeypatch.setattr(generation_module.generation_service._litellm, "chat_completion", litellm_must_not_run)
    monkeypatch.setattr(embedding_module.embedding_service._litellm, "embed", litellm_must_not_run)
    for module in (generation_module, embedding_module):
        monkeypatch.setattr(module, "check_sufficient_credits", lambda *_a, **_k: None)
        monkeypatch.setattr(module, "validate_model", lambda *_a, **_k: None)
    monkeypatch.setattr(generation_module, "augment_with_kb_context", _noop)
    monkeypatch.setattr(generation_module, "augment_with_skill_context", _noop)
    usage = []
    monkeypatch.setattr(generation_module, "_post_credit_usage", lambda _r, resp, _u: usage.append(("credit", resp.input_tokens, resp.output_tokens)))
    monkeypatch.setattr(generation_module, "_post_byok_usage", lambda _r, resp, _u: usage.append(("byok", resp.input_tokens, resp.output_tokens)))
    return built, usage


async def _noop(*_a, **_k):
    return None


def test_v2_generate_uses_the_library_with_the_resolved_credential_and_records_cached_tokens(monkeypatch):
    client = _FakeClient(response=_response_dict(text='{"a": 1}'))
    built, usage = _v2_setup(monkeypatch, client, api_base="https://proxy.example.com/v1")
    req = LLMGenerationRequest(provider="openai", model="gpt-4o", input=[{"role": "system", "content": "be brief"}, {"role": "user", "content": "hi"}],
                               json_schema={"type": "object"}, max_output_tokens=20, credential_name="my-key")

    response = _run(generation_module.generation_service.generate(req, _User()))

    call = client.calls[0]
    assert built == {"api_key": KEY, "base_url": "https://proxy.example.com/v1", "timeout": GENERATION_TIMEOUT_SECONDS}
    assert call["input"] == [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hi"}]
    assert call["text"] == {"format": {"type": "json_schema", "name": "response", "schema": {"type": "object"}, "strict": False}}
    assert "temperature" not in call and "top_p" not in call and call["max_output_tokens"] == 20
    assert call["prompt_cache_key"] == prompt_cache_params(_User.tenant_id, _User.space_id)["prompt_cache_key"]
    assert call["prompt_cache_retention"] == "24h"
    assert (response.output, response.status, response.finish_reason) == ('{"a": 1}', "completed", "stop")
    assert (response.input_tokens, response.input_cached_tokens, response.output_tokens) == (11, 3, 7)
    assert response.credential_name == "My Key"
    assert usage == [("credit", 11, 7), ("byok", 11, 7)]


def test_v2_generate_falls_back_without_cache_hint_when_rejected(monkeypatch):
    client = _FakeClient(response=_response_dict(), reject_cache_hint=True)
    _v2_setup(monkeypatch, client)

    response = _run(generation_module.generation_service.generate(
        LLMGenerationRequest(provider="openai", model="gpt-4o", input="hi"), _User()))

    assert (response.output, response.status) == ("hello", "completed")
    assert len(client.calls) == 2
    assert "prompt_cache_key" in client.calls[0]
    assert not any(key.startswith("prompt_cache") for key in client.calls[1])


def test_v2_generate_sends_reasoning_effort_only_to_reasoning_models(monkeypatch):
    client = _FakeClient(response=_response_dict())
    _v2_setup(monkeypatch, client)
    for model in ("gpt-4o", "gpt-5-mini"):
        _run(generation_module.generation_service.generate(
            LLMGenerationRequest(provider="openai", model=model, input="hi", reasoning_effort="low"), _User()))

    assert "reasoning" not in client.calls[0]
    assert client.calls[1]["reasoning"] == {"effort": "low"}


def test_v2_stream_stop_closes_the_openai_stream_at_once(monkeypatch):
    events = [SimpleNamespace(type="response.output_text.delta", delta="a")] * 3
    client = _FakeClient(events=events)
    _v2_setup(monkeypatch, client)
    monkeypatch.setattr(generation_module.v2_job_manager, "is_active", lambda _job: False)
    req = LLMGenerationRequest(provider="openai", model="gpt-4o", input="hi", stream=True)

    async def run():
        _, frames = await generation_service_start(req)
        return [json.loads(f) async for f in frames]

    async def generation_service_start(request):
        return await generation_module.generation_service.start_streaming(request, _User())

    frames = _run(run())

    assert client.stream.closed and frames[-1]["status"] == "cancelled"


def test_v2_generate_sends_reasoning_effort_and_maps_files(monkeypatch):
    client = _FakeClient(response=_response_dict(status="incomplete", reason="max_output_tokens"))
    _v2_setup(monkeypatch, client)
    image = "data:image/png;base64,AAAA"
    req = LLMGenerationRequest(provider="openai", model="gpt-5-mini", input="look", files=[image], reasoning_effort="low")

    response = _run(generation_module.generation_service.generate(req, _User()))

    call = client.calls[0]
    assert "temperature" not in call and "top_p" not in call and call["reasoning"] == {"effort": "low"}
    assert call["input"] == [{"role": "user", "content": [{"type": "input_text", "text": "look"}, {"type": "input_image", "image_url": image}]}]
    assert response.status == "incomplete" and response.finish_reason == "length"


def test_v2_generate_failure_is_a_502_with_the_provider_message_and_no_key(monkeypatch):
    client = _FakeClient(error=_status_error(429, f"Rate limit reached for {KEY}"))
    _v2_setup(monkeypatch, client)
    req = LLMGenerationRequest(provider="openai", model="gpt-4o", input="hi")

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(req, _User()))

    assert error.value.status_code == 502
    assert "Rate limit reached" in error.value.detail and KEY not in error.value.detail
    assert len(client.calls) == 1


def test_v2_stream_emits_deltas_then_final_with_counts(monkeypatch):
    done = _response_dict(text="ab")
    events = [
        SimpleNamespace(type="response.output_text.delta", delta="a"),
        SimpleNamespace(type="response.output_text.delta", delta="b"),
        SimpleNamespace(type="response.completed", response=_Dumpable(done)),
    ]
    client = _FakeClient(events=events)
    _, usage = _v2_setup(monkeypatch, client)
    req = LLMGenerationRequest(provider="openai", model="gpt-4o", input="hi", stream=True)

    async def run():
        job_id, frames = await generation_module.generation_service.start_streaming(req, _User())
        return [json.loads(f) async for f in frames]

    frames = _run(run())

    assert [f["output"] for f in frames] == ["a", "b", "ab"]
    assert (frames[-1]["status"], frames[-1]["input_tokens"], frames[-1]["input_cached_tokens"], frames[-1]["output_tokens"]) == ("completed", 11, 3, 7)
    assert client.calls[0]["stream"] is True and client.stream.closed
    assert client.calls[0]["prompt_cache_key"] == prompt_cache_params(_User.tenant_id, _User.space_id)["prompt_cache_key"]
    assert usage == [("credit", 11, 7), ("byok", 11, 7)]


def test_v2_stream_records_the_cache_line_from_the_final_chunk(monkeypatch):
    events = [
        SimpleNamespace(type="response.output_text.delta", delta="a"),
        SimpleNamespace(type="response.completed", response=_Dumpable(_response_dict(text="a"))),
    ]
    client = _FakeClient(events=events)
    real_credit, real_byok = generation_module._post_credit_usage, generation_module._post_byok_usage
    _v2_setup(monkeypatch, client)
    monkeypatch.setattr(generation_module, "_post_credit_usage", real_credit)
    monkeypatch.setattr(generation_module, "_post_byok_usage", real_byok)
    captured = []
    monkeypatch.setattr(generation_module, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(generation_module, "should_post_usage", lambda *_a: True)
    monkeypatch.setattr(generation_module, "should_record_byok", lambda *_a: False)
    monkeypatch.setattr(generation_module, "post_platform_credit_usage", lambda _provider, entries, _token: captured.append(entries))
    req = LLMGenerationRequest(
        provider="openai", model="gpt-4o", input="hi", stream=True,
        ref_type="Agent", ref_id="agent-1", ref_name="Agent", action="AgentExecution",
    )

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(req, _User())
        return [json.loads(f) async for f in frames]

    frames = _run(run())

    assert frames[-1]["input_cached_tokens"] == 3
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in captured[0]] == [
        ("Gpt4oInput", 11),
        ("Gpt4oCached", 3),
        ("Gpt4oOutput", 7),
    ]


def test_v2_usage_records_cache_line_for_platform_and_byok(monkeypatch):
    captured = []
    monkeypatch.setattr(generation_module, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(generation_module, "resolve_credential_name", lambda *_a, **_k: "My Key")
    monkeypatch.setattr(generation_module, "post_platform_credit_usage", lambda _provider, entries, _token: captured.append(("platform", entries)))
    monkeypatch.setattr(generation_module, "post_byok_usage", lambda _provider, entries, _token: captured.append(("byok", entries)))
    request = LLMGenerationRequest(
        provider="openai", model="gpt-4o", input="hi", ref_type="Agent", ref_id="agent-1", ref_name="Agent", action="AgentExecution",
    )
    response = LLMGenerationResponse(
        provider="openai", model="gpt-4o", output="hi", input_tokens=11, input_cached_tokens=3, output_tokens=7,
    )

    generation_module._post_credit_usage(request, response, _User())
    generation_module._post_byok_usage(request.model_copy(update={"credential_name": "my-key"}), response, _User())

    platform_entries = next(entries for kind, entries in captured if kind == "platform")
    byok_entries = next(entries for kind, entries in captured if kind == "byok")
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in platform_entries] == [
        ("Gpt4oInput", 11),
        ("Gpt4oCached", 3),
        ("Gpt4oOutput", 7),
    ]
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in byok_entries] == [
        ("Gpt4oInput", 11),
        ("Gpt4oCached", 3),
        ("Gpt4oOutput", 7),
    ]
    assert byok_entries[1]["CredentialName"] == "My Key"


def test_v2_embeddings_use_the_library_with_dimensions(monkeypatch):
    embeddings = SimpleNamespace(data=[SimpleNamespace(embedding=[0.5])], usage=SimpleNamespace(prompt_tokens=6, total_tokens=6))
    client = _FakeClient(embeddings=embeddings)
    built, _ = _v2_setup(monkeypatch, client)
    monkeypatch.setattr(embedding_module, "get_credit_service_type", lambda *_a, **_k: "OpenAIEmbedding3Small")
    monkeypatch.setattr(embedding_module.embedding_service, "_post_credit_usage", lambda *_a: None)
    monkeypatch.setattr(embedding_module.embedding_service, "_post_byok_usage", lambda *_a: None)
    req = EmbeddingRequest(provider="openai", model="text-embedding-3-small", input="hi", dimensions=256)

    response = _run(embedding_module.embedding_service.embed(req, _User()))

    assert client.calls[0] == {"model": "text-embedding-3-small", "input": ["hi"], "encoding_format": "float", "dimensions": 256}
    assert built["timeout"] == EMBEDDING_TIMEOUT_SECONDS
    assert response.embeddings == [[0.5]] and response.input_tokens == 6 and response.status == "completed"
