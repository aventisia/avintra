"""OpenRouter adapter: both text routes and both embedding routes go through one official client.

Run from ``apis/llmpipeline``:

    venv/Scripts/python.exe -m pytest tests/test_openrouter_sdk_adapter.py -q
"""

from __future__ import annotations

import asyncio
import json
import ssl
import threading
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import openai
import pytest
from fastapi import HTTPException

import app.features.litellm.embeddings.embedding_service as embedding_module
import app.features.litellm.text_generation.generation_service as generation_module
import app.features.llm_providers.openrouter.embeddings as openrouter_embeddings
import app.features.llm_providers.openrouter.provider as legacy_module
import app.features.llm_providers.openrouter.sdk as openrouter_sdk
import app.features.llm_providers.openrouter.text as openrouter_text
from app.core.config import settings
from app.features.litellm.core.schemas import EmbeddingRequest, LLMGenerationRequest
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.features.llm_providers.llm_providers_schemas import (
    EmbeddingRequest as EmbeddingRequestLegacy,
)
from app.features.llm_providers.llm_providers_schemas import LLMMessage, LLMRequest
from app.features.llm_providers.openrouter.sdk import (
    EMBEDDING_TIMEOUT_SECONDS,
    GENERATION_TIMEOUT_SECONDS,
    build_client,
    readable_error,
)

KEY = "sk-or-test-secret-key-1234567890"  # gitleaks:allow
CUSTOMER_KEY = "sk-or-customer-secret-key-0987654321"  # gitleaks:allow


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
    def __init__(self, *, response=None, events=None, error=None, embeddings=None):
        self.calls: list[dict] = []
        self._response, self._events, self._error, self._embeddings = (
            response,
            events,
            error,
            embeddings,
        )
        self.stream = None
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create_chat))
        self.embeddings = SimpleNamespace(create=self._create_embeddings)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def _create_chat(self, **kwargs):
        self.calls.append(kwargs)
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
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    body = {"error": {"message": message, "type": "invalid_request_error"}}
    response = httpx.Response(status, json=body, request=request)
    return openai.APIStatusError(message, response=response, body=body)


def _chat_response(
    text="hello",
    *,
    finish_reason="stop",
    prompt_tokens=11,
    completion_tokens=7,
    cached_tokens=3,
    reasoning_tokens=2,
    created=1_700_000_000,
):
    return {
        "id": "cmpl",
        "object": "chat.completion",
        "created": created,
        "model": "openai/gpt-4o",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "prompt_tokens_details": {"cached_tokens": cached_tokens},
            "completion_tokens_details": {"reasoning_tokens": reasoning_tokens},
        },
    }


def _sse(chunks: list[dict]) -> bytes:
    lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode()


class _User:
    user_id = "user-1"
    access_token = "jwt"
    space_id = "space-1"
    env_type = "dev"
    tenant_id = "tenant-1"
    username = "u"


def _run(coro):
    return asyncio.run(coro)


async def _collect(generator):
    return [item async for item in generator]


async def _noop(*_args, **_kwargs):
    return None


def _wire_client(monkeypatch, handler):
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(openrouter_sdk, "PublicHostTransport", lambda **_kwargs: httpx.MockTransport(wrapped))
    return seen


def _user():
    return _User()


def _v2_generation_deps(monkeypatch):
    usage = []
    monkeypatch.setattr(generation_module, "check_sufficient_credits", lambda *_a, **_k: None)
    monkeypatch.setattr(generation_module, "validate_model", lambda *_a, **_k: None)
    monkeypatch.setattr(generation_module, "augment_with_kb_context", _noop)
    monkeypatch.setattr(generation_module, "augment_with_skill_context", _noop)
    monkeypatch.setattr(
        generation_module,
        "_post_credit_usage",
        lambda _req, resp, _user: usage.append(
            ("credit", resp.input_tokens, resp.input_cached_tokens, resp.output_tokens)
        ),
    )
    monkeypatch.setattr(
        generation_module,
        "_post_byok_usage",
        lambda _req, resp, _user: usage.append(
            ("byok", resp.input_tokens, resp.input_cached_tokens, resp.output_tokens)
        ),
    )

    async def litellm_must_not_run(*_args, **_kwargs):
        raise AssertionError("OpenRouter must not go through LiteLLM")

    monkeypatch.setattr(generation_module.generation_service._litellm, "chat_completion", litellm_must_not_run)
    return usage


def _v2_embedding_deps(monkeypatch):
    monkeypatch.setattr(embedding_module, "check_sufficient_credits", lambda *_a, **_k: None)
    monkeypatch.setattr(embedding_module, "validate_model", lambda *_a, **_k: None)
    monkeypatch.setattr(embedding_module.embedding_service, "_post_credit_usage", lambda *_a: None)
    monkeypatch.setattr(embedding_module.embedding_service, "_post_byok_usage", lambda *_a: None)

    async def litellm_must_not_run(*_args, **_kwargs):
        raise AssertionError("OpenRouter must not go through LiteLLM")

    monkeypatch.setattr(embedding_module.embedding_service._litellm, "embed", litellm_must_not_run)


def _resolution(api_key=KEY, api_base=None, credential_name=None):
    kwargs = {"api_key": api_key} if api_key is not None else {}
    if api_base is not None:
        kwargs["api_base"] = api_base
    return SimpleNamespace(kwargs=kwargs, credential_name=credential_name)


# SDK client builder and security


def test_client_has_no_retries_and_keeps_timeout_and_openrouter_url():
    client = build_client(KEY, "https://proxy.example.com/v1/", GENERATION_TIMEOUT_SECONDS)
    assert client.max_retries == 0
    assert client.timeout == GENERATION_TIMEOUT_SECONDS
    assert str(client.base_url).rstrip("/") == "https://proxy.example.com/v1"
    assert str(build_client(KEY, None, EMBEDDING_TIMEOUT_SECONDS).base_url).rstrip("/") == (
        settings.OPENROUTER_API_URL.rstrip("/")
    )
    assert build_client(KEY, None, EMBEDDING_TIMEOUT_SECONDS).timeout == EMBEDDING_TIMEOUT_SECONDS


@pytest.mark.parametrize("ssl_verify", [True, False])
def test_default_client_uses_the_shared_public_host_transport_and_ssl_setting(monkeypatch, ssl_verify):
    monkeypatch.setattr(settings, "SSL_VERIFY", ssl_verify)

    client = build_client(KEY, "https://gateway.example.com/api/v1", GENERATION_TIMEOUT_SECONDS)

    transport = client._client._transport
    assert isinstance(transport, openrouter_sdk.PublicHostTransport)
    assert (transport._pool._ssl_context.verify_mode == ssl.CERT_REQUIRED) is ssl_verify
    assert client._client.follow_redirects is False


def test_default_client_ignores_environment_proxies(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.com:3128")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.com:3128")
    client = build_client(KEY, "https://gateway.example.com/api/v1", GENERATION_TIMEOUT_SECONDS)
    assert client._client.trust_env is False
    assert client._client._mounts == {}


def test_redirect_is_refused_without_following(monkeypatch):
    requests = []

    def handler(request):
        requests.append(str(request.url))
        if request.url.host == "customer.example.com":
            return httpx.Response(
                307,
                headers={"Location": "https://target.example.com/v1/chat/completions"},
                request=request,
            )
        return httpx.Response(200, json={"must_not_run": True}, request=request)

    monkeypatch.setattr(openrouter_sdk, "PublicHostTransport", lambda **_kwargs: httpx.MockTransport(handler))

    async def call():
        client = build_client(KEY, "https://customer.example.com/v1", GENERATION_TIMEOUT_SECONDS)
        try:
            return await client.chat.completions.create(
                model="openai/gpt-4o", messages=[{"role": "user", "content": "hi"}]
            )
        finally:
            await client.close()

    with pytest.raises(openai.APIStatusError) as error:
        _run(call())

    assert requests == ["https://customer.example.com/v1/chat/completions"]
    assert error.value.status_code == 307
    assert readable_error(error.value, KEY) == "Error code: 307"


def test_client_ignores_openai_environment_and_sends_only_the_openrouter_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-platform-env-key-000000")  # gitleaks:allow
    monkeypatch.setenv("OPENAI_ADMIN_KEY", "sk-openai-admin-env-key-111111")  # gitleaks:allow
    monkeypatch.setenv("OPENAI_ORG_ID", "org-platform")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-platform")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://env.example.com/v1")
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "X-Env-Leak: platform-value")

    seen = _wire_client(
        monkeypatch,
        lambda request: httpx.Response(200, json=_chat_response(), request=request),
    )

    async def call():
        client = build_client(KEY, "https://gateway.example.com/api/v1", GENERATION_TIMEOUT_SECONDS)
        try:
            await client.chat.completions.create(
                model="openai/gpt-4o", messages=[{"role": "user", "content": "hi"}]
            )
        finally:
            await client.close()

    _run(call())

    request = seen[0]
    assert str(request.url) == "https://gateway.example.com/api/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert "openai-organization" not in request.headers
    assert "openai-project" not in request.headers
    assert "x-env-leak" not in request.headers
    assert "sk-openai-platform-env-key-000000" not in str(request.headers)


def test_anonymous_client_needs_explicit_omission_and_sends_no_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-platform-env-key-000000")  # gitleaks:allow
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "Authorization: Bearer env-secret")
    seen = _wire_client(
        monkeypatch,
        lambda request: httpx.Response(200, json={"object": "list", "data": []}, request=request),
    )

    async def call():
        client = build_client(None, "https://gateway.example.com/api/v1", 5.0, allow_anonymous=True)
        try:
            async with client.models.with_streaming_response.list(
                extra_headers={"Authorization": openai.omit}
            ) as response:
                await response.read()
        finally:
            await client.close()

    _run(call())

    assert "authorization" not in seen[0].headers


def test_missing_key_is_rejected_unless_anonymous_is_allowed():
    with pytest.raises(openai.OpenAIError):
        build_client(None, "https://openrouter.ai/api/v1", 5.0)


def test_error_message_is_one_line_and_never_carries_the_key():
    error = _status_error(401, f"Incorrect key: {KEY}\nsecond line")
    message = readable_error(error, KEY)
    assert "\n" not in message
    assert KEY not in message
    assert message.startswith("Incorrect key: [hidden]")


# v2 text route


def test_v2_generate_wire_body_matches_litellm_openrouter_request(monkeypatch):
    seen = _wire_client(
        monkeypatch,
        lambda request: httpx.Response(
            200, json=_chat_response(text='{"a": 1}'), request=request
        ),
    )
    monkeypatch.setattr(
        openrouter_text,
        "resolve_credentials",
        lambda *_a, **_k: _resolution(api_base="https://gateway.example.com/api/v1", credential_name="My Key"),
    )
    usage = _v2_generation_deps(monkeypatch)
    image = "data:image/png;base64,AAAA"
    pdf = "data:application/pdf;base64,AA=="

    response = _run(
        generation_module.generation_service.generate(
            LLMGenerationRequest(
                provider="openrouter",
                model="openrouter/anthropic/claude-sonnet-4.5",
                input=[
                    {"role": "developer", "content": "be brief"},
                    {"role": "user", "content": "look"},
                    {"role": "assistant", "content": "noted"},
                    {"role": "model", "content": "still model"},
                ],
                files=[image, pdf],
                json_schema={"type": "object"},
                max_output_tokens=20,
                stop=["END"],
                seed=5,
                reasoning_effort="max",
                credential_name="my-key",
            ),
            _user(),
        )
    )

    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://gateway.example.com/api/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert body == {
        "model": "anthropic/claude-sonnet-4.5",
        "messages": [
            {"role": "system", "content": "be brief"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "look"},
                    {"type": "image_url", "image_url": {"url": image}},
                    {
                        "type": "file",
                        "file": {"file_data": pdf, "filename": "file.pdf"},
                    },
                ],
            },
            {"role": "assistant", "content": "noted"},
            {"role": "model", "content": "still model"},
        ],
        "max_tokens": 20,
        "stop": ["END"],
        "seed": 5,
        "reasoning_effort": "xhigh",
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "response", "schema": {"type": "object"}},
        },
        "stream": False,
        "usage": {"include": True},
    }
    assert "temperature" not in body and "top_p" not in body
    assert "stream_options" not in body and "output_type" not in body
    assert (response.output, response.status, response.finish_reason) == ('{"a": 1}', "completed", "stop")
    assert (response.input_tokens, response.input_cached_tokens, response.output_tokens) == (11, 0, 7)
    assert response.credential_name == "My Key"
    assert ("credit", 11, 0, 7) in usage


def test_v2_generate_plain_request_omits_optional_fields_and_keeps_low_reasoning(monkeypatch):
    seen = _wire_client(
        monkeypatch,
        lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request),
    )
    monkeypatch.setattr(openrouter_text, "resolve_credentials", lambda *_a, **_k: _resolution())
    _v2_generation_deps(monkeypatch)

    _run(
        generation_module.generation_service.generate(
            LLMGenerationRequest(
                provider="openrouter",
                model="openai/gpt-4o",
                input="hi",
                reasoning_effort="low",
            ),
            _user(),
        )
    )

    body = json.loads(seen[0].content)
    assert str(seen[0].url) == f"{settings.OPENROUTER_API_URL.rstrip('/')}/chat/completions"
    assert body == {
        "model": "openai/gpt-4o",
        "messages": [{"role": "user", "content": "hi"}],
        "reasoning_effort": "low",
        "stream": False,
        "usage": {"include": True},
    }


def test_v2_generate_json_object_keeps_response_format(monkeypatch):
    seen = _wire_client(
        monkeypatch,
        lambda request: httpx.Response(200, json=_chat_response(text="{}"), request=request),
    )
    monkeypatch.setattr(openrouter_text, "resolve_credentials", lambda *_a, **_k: _resolution())
    _v2_generation_deps(monkeypatch)

    _run(
        generation_module.generation_service.generate(
            LLMGenerationRequest(provider="openrouter", model="openai/gpt-4o", input="hi", is_json_output=True),
            _user(),
        )
    )

    body = json.loads(seen[0].content)
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0]["role"] == "system"


def test_v2_stream_wire_streams_deltas_and_records_input_output_only(monkeypatch):
    stream_body = _sse(
        [
            {
                "id": "x",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "openai/gpt-4o",
                "choices": [{"index": 0, "delta": {"role": "assistant", "content": "he"}, "finish_reason": None}],
            },
            {
                "id": "x",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "openai/gpt-4o",
                "choices": [{"index": 0, "delta": {"content": "llo"}, "finish_reason": "stop"}],
            },
            {
                "id": "x",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "openai/gpt-4o",
                "choices": [],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 7,
                    "total_tokens": 18,
                    "prompt_tokens_details": {"cached_tokens": 3},
                },
            },
        ]
    )
    seen = _wire_client(
        monkeypatch,
        lambda request: httpx.Response(
            200, headers={"Content-Type": "text/event-stream"}, content=stream_body, request=request
        ),
    )
    monkeypatch.setattr(openrouter_text, "resolve_credentials", lambda *_a, **_k: _resolution())
    usage = _v2_generation_deps(monkeypatch)
    req = LLMGenerationRequest(provider="openrouter", model="openai/gpt-4o", input="hi", stream=True)

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(req, _user())
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    body = json.loads(seen[0].content)
    assert body == {
        "model": "openai/gpt-4o",
        "messages": [{"role": "user", "content": "hi"}],
        "stream": True,
        "stream_options": {"include_usage": True},
        "usage": {"include": True},
    }
    assert [frame["output"] for frame in frames] == ["he", "llo", "hello"]
    assert frames[-1]["status"] == "completed"
    assert frames[-1]["finish_reason"] == "stop"
    assert (
        frames[-1]["input_tokens"],
        frames[-1]["input_cached_tokens"],
        frames[-1]["output_tokens"],
    ) == (11, 0, 7)
    assert ("credit", 11, 0, 7) in usage


def test_v2_stream_stop_closes_the_provider_stream_at_once(monkeypatch):
    events = [_Dumpable({"choices": [{"delta": {"content": "a"}, "finish_reason": None}]})] * 3
    client = _FakeClient(events=events)
    monkeypatch.setattr(openrouter_text, "resolve_credentials", lambda *_a, **_k: _resolution())
    monkeypatch.setattr(
        openrouter_text,
        "build_client",
        lambda *_a, **_k: client,
    )
    _v2_generation_deps(monkeypatch)
    monkeypatch.setattr(generation_module.v2_job_manager, "is_active", lambda _job: False)
    req = LLMGenerationRequest(provider="openrouter", model="openai/gpt-4o", input="hi", stream=True)

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(req, _user())
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert client.stream.closed
    assert frames[-1]["status"] == "cancelled"


@pytest.mark.parametrize(
    "base_url",
    [
        "https://gateway.example.com:badport/v1",
        "https://gateway.example.com:99999/v1",
        "https://gateway.example.com/v1\x00",
        "file:///etc/passwd",
    ],
)
def test_v2_generate_invalid_credential_url_is_a_502_with_a_safe_one_line_error(monkeypatch, base_url):
    monkeypatch.setattr(
        openrouter_text,
        "resolve_credentials",
        lambda *_a, **_k: _resolution(api_base=base_url),
    )
    _v2_generation_deps(monkeypatch)
    req = LLMGenerationRequest(
        provider="openrouter", model="openai/gpt-4o\nFAKE LOG LINE", input="hi"
    )

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(req, _user()))

    assert error.value.status_code == 502
    assert error.value.detail.startswith(
        "Provider 'openrouter' failed to complete the request for model 'openai/gpt-4o FAKE LOG LINE'."
    )
    assert "\n" not in error.value.detail
    assert KEY not in error.value.detail


@pytest.mark.parametrize(
    "base_url",
    [
        "https://gateway.example.com:badport/v1",
        "https://gateway.example.com:99999/v1",
        "https://gateway.example.com/v1\x00",
        "file:///etc/passwd",
    ],
)
def test_v2_stream_invalid_credential_url_emits_a_safe_one_line_error_frame(monkeypatch, base_url):
    monkeypatch.setattr(
        openrouter_text,
        "resolve_credentials",
        lambda *_a, **_k: _resolution(api_base=base_url),
    )
    _v2_generation_deps(monkeypatch)
    req = LLMGenerationRequest(provider="openrouter", model="openai/gpt-4o", input="hi", stream=True)

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(req, _user())
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert frames[-1]["done"] is True
    assert "Provider 'openrouter' failed to complete the request" in frames[-1]["error"]
    assert "\n" not in frames[-1]["error"]
    assert KEY not in frames[-1]["error"]


@pytest.mark.parametrize(
    "base_url",
    [
        "http://127.0.0.1:9/v1",
        "http://10.0.0.5/v1",
        "http://169.254.169.254/latest",
        "http://[::ffff:127.0.0.1]:9/v1",
        "http://localhost:9/v1",
    ],
)
def test_v2_generate_refuses_non_public_customer_url(monkeypatch, base_url):
    monkeypatch.setattr(
        openrouter_text,
        "resolve_credentials",
        lambda *_a, **_k: _resolution(api_base=base_url),
    )
    _v2_generation_deps(monkeypatch)
    req = LLMGenerationRequest(provider="openrouter", model="openai/gpt-4o", input="hi")

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(req, _user()))

    assert error.value.status_code == 502
    assert "non-public" in error.value.detail
    assert "\n" not in error.value.detail
    assert KEY not in error.value.detail


def test_v2_generate_failure_is_a_502_with_the_provider_message_and_no_key(monkeypatch):
    client = _FakeClient(error=_status_error(429, f"Rate limit reached for {KEY}\nslow down"))
    monkeypatch.setattr(openrouter_text, "resolve_credentials", lambda *_a, **_k: _resolution())
    monkeypatch.setattr(openrouter_text, "build_client", lambda *_a, **_k: client)
    _v2_generation_deps(monkeypatch)
    req = LLMGenerationRequest(provider="openrouter", model="openai/gpt-4o", input="hi")

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(req, _user()))

    assert error.value.status_code == 502
    assert "Rate limit reached" in error.value.detail
    assert "\n" not in error.value.detail
    assert KEY not in error.value.detail
    assert len(client.calls) == 1


_FAILED_IN_A_200_REPLY = [
    {"error": {"code": 429, "message": f"rate limited\nfor {KEY}"}},
    {
        **_chat_response(text="partial", finish_reason="error"),
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "partial"},
                "finish_reason": "error",
                "error": {"code": 502, "message": f"rate limited\nfor {KEY}"},
            }
        ],
    },
    _chat_response(text="", finish_reason="error"),
]


@pytest.mark.parametrize("reply", _FAILED_IN_A_200_REPLY)
def test_v2_generate_failure_inside_a_200_reply_is_a_502_and_records_no_usage(monkeypatch, reply):
    _wire_client(monkeypatch, lambda request: httpx.Response(200, json=reply, request=request))
    monkeypatch.setattr(openrouter_text, "resolve_credentials", lambda *_a, **_k: _resolution())
    usage = _v2_generation_deps(monkeypatch)
    req = LLMGenerationRequest(provider="openrouter", model="openai/gpt-4o", input="hi")

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(req, _user()))

    assert error.value.status_code == 502
    assert "rate limited" in error.value.detail or "could not complete" in error.value.detail
    assert "\n" not in error.value.detail
    assert KEY not in error.value.detail
    assert usage == []


@pytest.mark.parametrize("reply", _FAILED_IN_A_200_REPLY)
def test_legacy_generate_failure_inside_a_200_reply_is_failed_and_records_no_usage(monkeypatch, reply):
    provider, posted, _byok, _seen = _legacy_provider(
        monkeypatch, lambda request: httpx.Response(200, json=reply, request=request)
    )

    response = _run(provider.generate_llm_response(_legacy_request(stream=False), _user()))

    assert response.status == "failed"
    assert KEY not in response.error
    assert posted == []


def test_legacy_embeddings_without_a_usage_block_still_return_the_vectors(monkeypatch):
    reply = {"object": "list", "data": [{"object": "embedding", "embedding": [0.1], "index": 0}], "model": "m"}
    provider, _posted, _byok, _seen = _legacy_provider(
        monkeypatch, lambda request: httpx.Response(200, json=reply, request=request)
    )
    request = EmbeddingRequestLegacy(
        provider="openrouter", model="openai/text-embedding-3-small", input="hi", action="AgentExecution"
    )

    response = _run(provider.generate_embeddings(request, _user()))

    assert response.status == "completed"
    assert response.embeddings == [[0.1]]
    assert response.input_tokens == 0


def test_v2_stream_failure_emits_a_redacted_error_frame(monkeypatch):
    client = _FakeClient(error=_status_error(401, f"Bad key {KEY}\nline2"))
    monkeypatch.setattr(openrouter_text, "resolve_credentials", lambda *_a, **_k: _resolution())
    monkeypatch.setattr(openrouter_text, "build_client", lambda *_a, **_k: client)
    _v2_generation_deps(monkeypatch)
    req = LLMGenerationRequest(provider="openrouter", model="openai/gpt-4o", input="hi", stream=True)

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(req, _user())
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert frames[-1]["done"] is True
    assert "Bad key" in frames[-1]["error"]
    assert KEY not in frames[-1]["error"]
    assert "\n" not in frames[-1]["error"]


# v2 embedding route


def test_v2_embeddings_wire_body_and_tokens(monkeypatch):
    seen = _wire_client(
        monkeypatch,
        lambda request: httpx.Response(
            200,
            json={
                "object": "list",
                "data": [{"object": "embedding", "embedding": [0.1, 0.2], "index": 0}],
                "model": "openai/text-embedding-3-small",
                "usage": {"prompt_tokens": 5, "total_tokens": 5},
            },
            request=request,
        ),
    )
    monkeypatch.setattr(
        openrouter_embeddings,
        "resolve_credentials",
        lambda *_a, **_k: _resolution(api_base="https://gateway.example.com/api/v1", credential_name="My Key"),
    )
    _v2_embedding_deps(monkeypatch)
    req = EmbeddingRequest(
        provider="openrouter",
        model="openrouter/openai/text-embedding-3-small",
        input="hi",
        dimensions=256,
        credential_name="my-key",
    )

    response = _run(embedding_module.embedding_service.embed(req, _user()))

    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://gateway.example.com/api/v1/embeddings"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert body == {
        "model": "openai/text-embedding-3-small",
        "input": ["hi"],
        "encoding_format": "float",
        "dimensions": 256,
    }
    assert response.embeddings == [[0.1, 0.2]]
    assert response.input_tokens == 5
    assert response.status == "completed"
    assert response.credential_name == "My Key"


def test_v2_embeddings_use_total_tokens_when_prompt_tokens_absent_and_omit_dimensions(monkeypatch):
    client = _FakeClient(
        embeddings=SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.5])],
            usage=SimpleNamespace(prompt_tokens=None, total_tokens=9),
        )
    )
    monkeypatch.setattr(openrouter_embeddings, "resolve_credentials", lambda *_a, **_k: _resolution())
    monkeypatch.setattr(openrouter_embeddings, "build_client", lambda *_a, **_k: client)
    _v2_embedding_deps(monkeypatch)
    req = EmbeddingRequest(
        provider="openrouter", model="openai/text-embedding-3-small", input=["a", "b"]
    )

    response = _run(embedding_module.embedding_service.embed(req, _user()))

    assert client.calls[0] == {
        "model": "openai/text-embedding-3-small",
        "input": ["a", "b"],
        "encoding_format": "float",
    }
    assert response.embeddings == [[0.5]]
    assert response.input_tokens == 9


@pytest.mark.parametrize(
    "base_url",
    [
        "https://gateway.example.com:badport/v1",
        "https://gateway.example.com:99999/v1",
        "https://gateway.example.com/v1\x00",
        "file:///etc/passwd",
    ],
)
def test_v2_embeddings_invalid_credential_url_is_a_502_with_a_safe_one_line_error(monkeypatch, base_url):
    monkeypatch.setattr(
        openrouter_embeddings,
        "resolve_credentials",
        lambda *_a, **_k: _resolution(api_base=base_url),
    )
    _v2_embedding_deps(monkeypatch)
    req = EmbeddingRequest(
        provider="openrouter",
        model="openai/text-embedding-3-small\nFAKE LOG LINE",
        input="hi",
        credential_name="my-key",
    )

    with pytest.raises(HTTPException) as error:
        _run(embedding_module.embedding_service.embed(req, _user()))

    assert error.value.status_code == 502
    assert error.value.detail.startswith(
        "Provider 'openrouter' failed to compute embeddings for model 'openai/text-embedding-3-small FAKE LOG LINE'."
    )
    assert "\n" not in error.value.detail
    assert KEY not in error.value.detail


@pytest.mark.parametrize(
    "base_url",
    ["http://127.0.0.1:9/v1", "http://169.254.169.254/latest"],
)
def test_v2_embeddings_refuses_non_public_customer_url(monkeypatch, base_url):
    monkeypatch.setattr(
        openrouter_embeddings,
        "resolve_credentials",
        lambda *_a, **_k: _resolution(api_base=base_url),
    )
    _v2_embedding_deps(monkeypatch)
    req = EmbeddingRequest(
        provider="openrouter",
        model="openai/text-embedding-3-small",
        input="hi",
        credential_name="my-key",
    )

    with pytest.raises(HTTPException) as error:
        _run(embedding_module.embedding_service.embed(req, _user()))

    assert error.value.status_code == 502
    assert "non-public" in error.value.detail
    assert "\n" not in error.value.detail
    assert KEY not in error.value.detail


def test_v2_embeddings_failure_is_a_502_with_the_provider_message_and_no_key(monkeypatch):
    client = _FakeClient(error=_status_error(429, f"Rate {KEY}\nretry later"))
    monkeypatch.setattr(openrouter_embeddings, "resolve_credentials", lambda *_a, **_k: _resolution())
    monkeypatch.setattr(openrouter_embeddings, "build_client", lambda *_a, **_k: client)
    _v2_embedding_deps(monkeypatch)
    req = EmbeddingRequest(provider="openrouter", model="openai/text-embedding-3-small", input="hi")

    with pytest.raises(HTTPException) as error:
        _run(embedding_module.embedding_service.embed(req, _user()))

    assert error.value.status_code == 502
    assert "Rate" in error.value.detail
    assert KEY not in error.value.detail
    assert "\n" not in error.value.detail
    assert len(client.calls) == 1


# legacy route


def _legacy_provider(monkeypatch, handler=None, *, api_url="https://default.example.com/api/v1", api_key=KEY):
    posted = []
    byok = []
    if handler is not None:
        seen = _wire_client(monkeypatch, handler)
    else:
        seen = []
    monkeypatch.setattr(legacy_module, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(legacy_module.CreditManagerService, "has_sufficient_credits", lambda *_a, **_k: True)
    monkeypatch.setattr(
        legacy_module.CreditManagerService,
        "post_credit_usage",
        lambda _self, **kwargs: posted.append(kwargs),
    )
    monkeypatch.setattr(
        legacy_module.ByokUsageManager,
        "post_byok_usage",
        lambda _self, **kwargs: byok.append(kwargs),
    )
    provider = legacy_module.OpenRouterProvider(api_url=api_url, api_key=api_key)
    return provider, posted, byok, seen


def _legacy_request(**overrides):
    values = dict(provider="openrouter", model="google/gemini-2.5-flash", input="hi")
    values.update(overrides)
    return LLMRequest(**values)


def test_legacy_generate_wire_body_response_and_platform_credits(monkeypatch):
    handler = lambda request: httpx.Response(
        200, json=_chat_response(text="hello", finish_reason="length"), request=request
    )
    provider, posted, _byok, seen = _legacy_provider(monkeypatch, handler)

    response = _run(
        provider.generate_llm_response(
            _legacy_request(
                model="openrouter/anthropic/claude-4.5-sonnet",
                input=[
                    LLMMessage(role="system", content="sys"),
                    LLMMessage(role="user", content="hi"),
                ],
                max_output_tokens=50,
                stream=False,
                ref_type="Agent",
                ref_id="agent-1",
                ref_name="Agent",
                action="AgentExecution",
            ),
            _user(),
        )
    )

    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://default.example.com/api/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert body == {
        "model": "anthropic/claude-4.5-sonnet",
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hi"},
        ],
        "stream": False,
        "max_tokens": 50,
        "response_format": None,
        "output_type": "text",
    }
    assert response.output == "hello"
    assert response.status == "success"
    assert response.finish_reason == "length"
    assert response.created_on == datetime.fromtimestamp(1_700_000_000, tz=timezone.utc)
    assert (
        response.input_tokens,
        response.input_cached_tokens,
        response.output_tokens,
        response.output_reasoning_tokens,
    ) == (11, 3, 7, 2)
    assert len(posted) == 1
    assert posted[0]["task"] == "openrouter"
    assert posted[0]["jwt"] == _User.access_token
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in posted[0]["request"]] == [
        ("Claude45SonnetInput", 11),
        ("Claude45SonnetCached", 3),
        ("Claude45SonnetOutput", 7),
    ]
    assert posted[0]["request"][0]["RefType"] == "Agent"
    assert posted[0]["request"][0]["TriggeredByAgent"] == "Agent"


def test_legacy_messages_map_every_role_to_an_openrouter_role(monkeypatch):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, _posted, _byok, seen = _legacy_provider(monkeypatch, handler)

    _run(
        provider.generate_llm_response(
            _legacy_request(
                input=[
                    LLMMessage(role="system", content="s"),
                    LLMMessage(role="developer", content="d"),
                    LLMMessage(role="user", content="u"),
                    LLMMessage(role="assistant", content="a"),
                    LLMMessage(role="model", content="m"),
                ]
            ),
            _user(),
        )
    )

    messages = json.loads(seen[0].content)["messages"]
    assert [(m["role"], m["content"]) for m in messages] == [
        ("system", "s"),
        ("system", "d"),
        ("user", "u"),
        ("assistant", "a"),
        ("assistant", "m"),
    ]


def test_legacy_generate_json_object_and_schema_payloads(monkeypatch):
    handler = lambda request: httpx.Response(
        200, json=_chat_response(text='{"ok": true}'), request=request
    )
    provider, _posted, _byok, seen = _legacy_provider(monkeypatch, handler)

    response = _run(provider.generate_llm_response(_legacy_request(is_json_output=True), _user()))
    assert json.loads(seen[0].content)["response_format"] == {"type": "json_object"}
    assert "output_type" not in json.loads(seen[0].content)
    assert response.output == {"ok": True}

    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    _run(provider.generate_llm_response(_legacy_request(json_schema=schema), _user()))
    assert json.loads(seen[1].content)["response_format"] == {
        "type": "json_object",
        "json_schema": schema,
    }


def test_legacy_attaches_files_to_the_last_user_message(monkeypatch, tmp_path):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, _posted, _byok, seen = _legacy_provider(monkeypatch, handler)
    image = "data:image/png;base64,AAAA"
    audio = "data:audio/wav;base64,UklGRg=="
    document = "data:application/pdf;base64,AA=="

    _run(provider.generate_llm_response(_legacy_request(input="read", files=[image, audio, document]), _user()))

    messages = json.loads(seen[0].content)["messages"]
    assert messages == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "read"},
                {"type": "image_url", "image_url": {"url": image}},
                {"type": "input_audio", "input_audio": {"data": "UklGRg==", "format": "wav"}},
                {"type": "file", "file": {"filename": "file", "file_data": document}},
            ],
        }
    ]


def test_legacy_stream_yields_deltas_then_final_and_records_all_tokens(monkeypatch):
    stream_body = _sse(
        [
            {
                "id": "x",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "m",
                "choices": [{"index": 0, "delta": {"content": "a"}, "finish_reason": None}],
            },
            {
                "id": "x",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "m",
                "choices": [{"index": 0, "delta": {"content": "b"}, "finish_reason": "stop"}],
            },
            {
                "id": "x",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "m",
                "choices": [],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 7,
                    "total_tokens": 18,
                    "prompt_tokens_details": {"cached_tokens": 3},
                    "completion_tokens_details": {"reasoning_tokens": 2},
                },
            },
        ]
    )
    handler = lambda request: httpx.Response(
        200, headers={"Content-Type": "text/event-stream"}, content=stream_body, request=request
    )
    provider, posted, _byok, seen = _legacy_provider(monkeypatch, handler)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(
            _collect(
                provider.stream_llm_response(
                    _legacy_request(stream=True, ref_type="Agent", ref_id="agent-1", ref_name="Agent"),
                    "job-1",
                    _user(),
                )
            )
        )
    finally:
        active_llm_jobs.pop("job-1", None)

    body = json.loads(seen[0].content)
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["response_format"] is None and body["output_type"] == "text"
    assert [json.loads(frame)["output"] for frame in frames] == ["a", "b", "ab"]
    final = json.loads(frames[-1])
    assert final["status"] == "success"
    assert final["finish_reason"] == "stop"
    assert (
        final["input_tokens"],
        final["input_cached_tokens"],
        final["output_tokens"],
        final["output_reasoning_tokens"],
    ) == (11, 3, 7, 2)
    assert len(posted) == 1
    assert [(e["ServiceType"], e["ConsumedUnit"]) for e in posted[0]["request"]] == [
        ("Gemini2.5FlashInput", 11),
        ("Gemini2.5FlashCached", 3),
        ("Gemini2.5FlashOutput", 7),
    ]


def test_legacy_stream_stops_on_cancel_and_closes_the_provider_stream(monkeypatch):
    events = [
        _Dumpable({"choices": [{"delta": {"content": "a"}, "finish_reason": None}]}),
        _Dumpable({"choices": [{"delta": {"content": "b"}, "finish_reason": "stop"}]}),
    ]
    client = _FakeClient(events=events)
    provider, _posted, _byok, _seen = _legacy_provider(monkeypatch)
    monkeypatch.setattr(legacy_module, "build_client", lambda *_a, **_k: client)
    active_llm_jobs["job-1"] = object()
    try:
        async def run():
            stream = provider.stream_llm_response(_legacy_request(stream=True), "job-1", _user())
            first = await stream.__anext__()
            active_llm_jobs.pop("job-1")
            return first, [frame async for frame in stream]

        first, rest = _run(run())
    finally:
        active_llm_jobs.pop("job-1", None)

    assert json.loads(first)["output"] == "a"
    assert len(rest) == 1
    final = json.loads(rest[0])
    assert final["output"] == "a"
    assert final["status"] == "success"
    assert client.stream.closed


def test_legacy_generate_failure_is_failed_response_without_the_key_and_no_retry(monkeypatch):
    handler = lambda request: httpx.Response(
        401,
        json={"error": {"message": f"Incorrect API key provided: {KEY}\nsecond line"}},
        request=request,
    )
    provider, posted, _byok, seen = _legacy_provider(monkeypatch, handler)

    response = _run(provider.generate_llm_response(_legacy_request(), _user()))

    assert response.status == "failed" and response.finish_reason == "error"
    assert "Incorrect API key" in response.error
    assert KEY not in response.error
    assert "\n" not in response.error
    assert len(seen) == 1 and posted == []


def test_legacy_fixed_credit_agents_skip_platform_credit_posting(monkeypatch):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, posted, _byok, _seen = _legacy_provider(monkeypatch, handler)
    monkeypatch.setattr(legacy_module, "agent_has_fixed_credits", lambda *_a: True)

    response = _run(provider.generate_llm_response(_legacy_request(ref_id="agent-1"), _user()))

    assert response.status == "success" and posted == []


def test_legacy_byok_uses_credential_url_and_key_and_records_byok_usage(monkeypatch):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, posted, byok, seen = _legacy_provider(monkeypatch, handler, api_key=KEY)
    monkeypatch.setattr(
        legacy_module.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda *_a, **_k: {
            "Name": "Customer Key",
            "data": {"ApiKey": CUSTOMER_KEY, "Url": "https://customer.example.com/api/v1/"},
        },
    )
    monkeypatch.setattr(
        legacy_module.CreditManagerService,
        "has_sufficient_credits",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("platform credits must not be checked for BYOK")),
    )

    response = _run(
        provider.generate_llm_response(
            _legacy_request(
                credential_name="customer-key",
                ref_type="Agent",
                ref_id="agent-1",
                ref_name="Agent",
                action="AgentExecution",
            ),
            _user(),
        )
    )

    request = seen[0]
    assert str(request.url) == "https://customer.example.com/api/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {CUSTOMER_KEY}"
    assert KEY not in request.headers["authorization"]
    assert response.status == "success" and posted == []
    assert len(byok) == 1
    assert byok[0]["task"] == "openrouter"
    entries = byok[0]["request"]
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in entries] == [
        ("Gemini2.5FlashInput", 11),
        ("Gemini2.5FlashCached", 3),
        ("Gemini2.5FlashOutput", 7),
    ]
    assert all(entry["CredentialName"] == "Customer Key" for entry in entries)
    assert all(entry["Provider"] == "openrouter" for entry in entries)
    assert all(entry["SpaceId"] == _User.space_id for entry in entries)


def test_legacy_byok_vault_lookup_runs_off_the_event_loop(monkeypatch):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, _posted, _byok, _seen = _legacy_provider(monkeypatch, handler)
    worker_threads = []

    def _vault_lookup(*_args, **_kwargs):
        worker_threads.append(threading.get_ident())
        return {
            "Name": "Customer Key",
            "data": {"ApiKey": CUSTOMER_KEY, "Url": "https://customer.example.com/api/v1"},
        }

    monkeypatch.setattr(
        legacy_module.VaultCredentialManager, "get_vault_credential_secret_by_name", _vault_lookup
    )

    response = _run(provider.generate_llm_response(_legacy_request(credential_name="customer-key"), _user()))

    assert response.status == "success"
    assert worker_threads and worker_threads[0] != threading.get_ident()


def test_legacy_byok_uses_credential_host_when_url_is_absent(monkeypatch):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, _posted, _byok, seen = _legacy_provider(monkeypatch, handler)
    monkeypatch.setattr(
        legacy_module.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda *_a, **_k: {"ApiKey": CUSTOMER_KEY, "Host": "https://host.example.com/api/v1"},
    )

    response = _run(provider.generate_llm_response(_legacy_request(credential_name="customer-key"), _user()))

    assert response.status == "success"
    assert str(seen[0].url) == "https://host.example.com/api/v1/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {CUSTOMER_KEY}"


def test_legacy_byok_missing_key_is_rejected_without_platform_fallback(monkeypatch):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, posted, byok, seen = _legacy_provider(monkeypatch, handler, api_key=KEY)
    monkeypatch.setattr(
        legacy_module.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda *_a, **_k: {"data": {"Url": "https://customer.example.com/api/v1"}},
    )

    with pytest.raises(HTTPException) as error:
        _run(provider.generate_llm_response(_legacy_request(credential_name="customer-key"), _user()))
    assert error.value.status_code == 400
    assert error.value.detail == "Invalid BYOK credentials"
    assert seen == [] and posted == [] and byok == []


@pytest.mark.parametrize(
    "base_url",
    ["http://127.0.0.1:9/v1", "http://10.0.0.5/v1", "http://169.254.169.254/latest"],
)
def test_legacy_byok_non_public_url_is_refused_without_connecting(monkeypatch, base_url):
    provider, posted, byok, _seen = _legacy_provider(monkeypatch)
    monkeypatch.setattr(
        legacy_module.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda *_a, **_k: {"data": {"ApiKey": CUSTOMER_KEY, "Url": base_url}},
    )

    response = _run(
        provider.generate_llm_response(_legacy_request(credential_name="customer-key"), _user())
    )

    assert response.status == "failed" and response.finish_reason == "error"
    assert "non-public" in response.error
    assert CUSTOMER_KEY not in response.error and "\n" not in response.error
    assert posted == [] and byok == []


def test_legacy_insufficient_platform_credits_is_a_400_before_any_call(monkeypatch):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, _posted, _byok, seen = _legacy_provider(monkeypatch, handler)
    monkeypatch.setattr(legacy_module.CreditManagerService, "has_sufficient_credits", lambda *_a, **_k: False)

    with pytest.raises(HTTPException) as error:
        _run(provider.generate_llm_response(_legacy_request(), _user()))
    assert error.value.status_code == 400
    assert error.value.detail == "Insufficient credits"
    assert seen == []


def test_legacy_embeddings_wire_body_response_and_credit(monkeypatch):
    handler = lambda request: httpx.Response(
        200,
        json={
            "object": "list",
            "data": [
                {"object": "embedding", "embedding": [0.1, 0.2], "index": 0},
                {"object": "embedding", "embedding": [0.3, 0.4], "index": 1},
            ],
            "model": "openai/text-embedding-3-small",
            "usage": {"prompt_tokens": 5, "total_tokens": 5},
        },
        request=request,
    )
    provider, posted, _byok, seen = _legacy_provider(monkeypatch, handler)
    request = SimpleNamespace(
        provider="openrouter",
        model="openrouter/openai/text-embedding-3-small",
        input="hi",
        encoding_format="float",
        dimensions=256,
        credential_name=None,
        reference_type="Doc",
        reference_id="doc-1",
        reference_name="Doc",
        action="AgentExecution",
    )

    response = _run(provider.generate_embeddings(request, _user()))

    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://default.example.com/api/v1/embeddings"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert body == {
        "model": "openai/text-embedding-3-small",
        "input": "hi",
        "encoding_format": "float",
        "dimensions": 256,
    }
    assert response.embeddings == [[0.1, 0.2], [0.3, 0.4]]
    assert response.input_tokens == 5
    assert response.status == "completed"
    assert response.created_on is not None and response.time_taken is not None
    assert len(posted) == 1
    assert posted[0]["task"] == "openrouter"
    assert posted[0]["jwt"] == _User.access_token
    assert posted[0]["request"] == [
        {
            "ServiceType": "OpenRouterOpenAIEmbedding3Small",
            "ConsumedUnit": 5,
            "RefType": "Doc",
            "RefId": "doc-1",
            "RefName": "Doc",
            "Action": "AgentExecution",
            "TriggeredByAgent": None,
            "SpaceId": _User.space_id,
        }
    ]


def test_legacy_embeddings_byok_uses_customer_url_and_posts_byok_usage(monkeypatch):
    handler = lambda request: httpx.Response(
        200,
        json={
            "object": "list",
            "data": [{"object": "embedding", "embedding": [0.1], "index": 0}],
            "model": "openai/text-embedding-3-small",
            "usage": {"prompt_tokens": 4, "total_tokens": 4},
        },
        request=request,
    )
    provider, posted, byok, seen = _legacy_provider(monkeypatch, handler)
    monkeypatch.setattr(
        legacy_module.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda *_a, **_k: {
            "Name": "Customer Key",
            "data": {"ApiKey": CUSTOMER_KEY, "Url": "https://customer.example.com/api/v1"},
        },
    )
    request = SimpleNamespace(
        provider="openrouter",
        model="openai/text-embedding-3-small",
        input="hi",
        encoding_format="float",
        dimensions=None,
        credential_name="customer-key",
        reference_type="Doc",
        reference_id="doc-1",
        reference_name="Doc",
        action="AgentExecution",
    )

    response = _run(provider.generate_embeddings(request, _user()))

    assert response.status == "completed" and posted == []
    assert str(seen[0].url) == "https://customer.example.com/api/v1/embeddings"
    assert seen[0].headers["authorization"] == f"Bearer {CUSTOMER_KEY}"
    assert len(byok) == 1
    assert byok[0]["request"][0]["ServiceType"] == "OpenRouterOpenAIEmbedding3Small"
    assert byok[0]["request"][0]["CredentialName"] == "Customer Key"
    assert byok[0]["request"][0]["ConsumedUnit"] == 4


def test_legacy_embeddings_refuses_non_public_byok_url(monkeypatch):
    provider, posted, byok, _seen = _legacy_provider(monkeypatch)
    monkeypatch.setattr(
        legacy_module.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda *_a, **_k: {"data": {"ApiKey": CUSTOMER_KEY, "Url": "http://127.0.0.1:9/v1"}},
    )
    request = SimpleNamespace(
        provider="openrouter",
        model="openai/text-embedding-3-small",
        input="hi",
        encoding_format="float",
        dimensions=None,
        credential_name="customer-key",
        reference_type="Doc",
        reference_id="doc-1",
        reference_name="Doc",
        action="AgentExecution",
    )

    response = _run(provider.generate_embeddings(request, _user()))

    assert response.status == "failed" and response.embeddings == []
    assert "non-public" in response.error
    assert CUSTOMER_KEY not in response.error and "\n" not in response.error
    assert posted == [] and byok == []


def test_legacy_embeddings_failure_is_failed_response_without_the_key(monkeypatch):
    handler = lambda request: httpx.Response(
        401,
        json={"error": {"message": f"Bad key {KEY}\nsecond line"}},
        request=request,
    )
    provider, posted, _byok, seen = _legacy_provider(monkeypatch, handler)
    request = SimpleNamespace(
        provider="openrouter",
        model="openai/text-embedding-3-small",
        input="hi",
        encoding_format="float",
        dimensions=None,
        credential_name=None,
        reference_type="",
        reference_id="",
        reference_name="",
        action="",
    )

    response = _run(provider.generate_embeddings(request, _user()))

    assert response.status == "failed" and response.embeddings == []
    assert "Bad key" in response.error
    assert KEY not in response.error and "\n" not in response.error
    assert len(seen) == 1 and posted == []


def test_legacy_provider_uses_fallback_service_names_for_unmapped_models(monkeypatch):
    handler = lambda request: httpx.Response(200, json=_chat_response(text="ok"), request=request)
    provider, posted, _byok, _seen = _legacy_provider(monkeypatch, handler)

    _run(
        provider.generate_llm_response(
            _legacy_request(model="provider/my-model-x", ref_name="Agent"), _user()
        )
    )

    assert [(e["ServiceType"], e["ConsumedUnit"]) for e in posted[0]["request"]] == [
        ("MyModelXInput", 11),
        ("MyModelXCached", 3),
        ("MyModelXOutput", 7),
    ]
