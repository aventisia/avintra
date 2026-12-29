"""Gemini adapter: both text routes and both embedding routes go through the official google-genai library.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_gemini_sdk_adapter.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from google.genai import types
from google.genai.errors import APIError as GoogleAPIError
from google.genai.errors import ClientError, ServerError

import app.features.litellm.embeddings.embedding_service as embedding_module
import app.features.litellm.embeddings.gemini_embeddings as gemini_embeddings
import app.features.litellm.text_generation.gemini_text as gemini_text
import app.features.litellm.text_generation.generation_service as generation_module
import app.features.llm_providers.gemini_sdk as gemini_sdk
import app.features.llm_providers.llm_providers_gemini as legacy_module
from app.core.config import settings
from app.features.litellm.core.schemas import EmbeddingRequest, LLMGenerationRequest, LLMGenerationResponse
from app.features.llm_providers.llm_job_manager import active_llm_jobs
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.llm_providers.llm_providers_utils import extract_error_message
from app.features.llm_providers.gemini_sdk import (
    EMBEDDING_TIMEOUT_SECONDS,
    GENERATION_TIMEOUT_SECONDS,
    build_client,
    readable_error,
)
from app.utils.errors import one_line, redact_secrets

KEY = "AIza-test-secret-key-1234567890"  # gitleaks:allow


class _User:
    user_id = "user-1"
    access_token = "jwt"
    space_id = "space-1"
    env_type = "dev"
    tenant_id = "tenant-1"
    username = "u"


def _user() -> _User:
    return _User()


def _run(coro):
    return asyncio.run(coro)


async def _collect(generator):
    return [item async for item in generator]


async def _noop(*_args, **_kwargs):
    return None


class _FakeStream:
    def __init__(self, events, error=None):
        self._events = list(events)
        self._error = error
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._events:
            return self._events.pop(0)
        if self._error is not None:
            error, self._error = self._error, None
            raise error
        raise StopAsyncIteration

    async def aclose(self):
        self.closed = True


class _FakeModels:
    def __init__(self, owner):
        self.owner = owner

    async def generate_content(self, **kwargs):
        self.owner.generate_calls.append(kwargs)
        if self.owner.error is not None:
            raise self.owner.error
        return self.owner.response

    async def generate_content_stream(self, **kwargs):
        self.owner.stream_calls.append(kwargs)
        if self.owner.stream_open_error is not None:
            raise self.owner.stream_open_error
        stream = _FakeStream(self.owner.events, error=self.owner.stream_error)
        self.owner.streams.append(stream)
        return stream

    async def embed_content(self, **kwargs):
        self.owner.embed_calls.append(kwargs)
        if self.owner.error is not None:
            raise self.owner.error
        return self.owner.embed_response


class _FakeAio:
    def __init__(self, owner):
        self.owner = owner
        self.models = _FakeModels(owner)

    async def aclose(self):
        self.owner.closed = True


class _FakeClient:
    def __init__(
        self,
        *,
        response=None,
        events=None,
        embed_response=None,
        error=None,
        stream_error=None,
        stream_open_error=None,
    ):
        self.response = response
        self.events = events or []
        self.embed_response = embed_response
        self.error = error
        self.stream_error = stream_error
        self.stream_open_error = stream_open_error
        self.generate_calls: list[dict] = []
        self.stream_calls: list[dict] = []
        self.embed_calls: list[dict] = []
        self.streams: list[_FakeStream] = []
        self.closed = False
        self.closed_sync = False
        self.aio = _FakeAio(self)

    def close(self):
        self.closed_sync = True


def _usage(
    *,
    prompt=10,
    candidates=4,
    cached=0,
    thoughts=0,
    total=None,
    tool=0,
):
    if total is None:
        total = prompt + candidates + thoughts + tool
    data = {
        "promptTokenCount": prompt,
        "candidatesTokenCount": candidates,
        "cachedContentTokenCount": cached,
        "thoughtsTokenCount": thoughts,
        "totalTokenCount": total,
    }
    if tool:
        data["toolUsePromptTokenCount"] = tool
    return data


def _response(
    text="hello",
    finish_reason="STOP",
    *,
    thought_text=None,
    prompt=10,
    candidates=4,
    cached=0,
    thoughts=0,
    total=None,
    tool=0,
    candidate=True,
    block_reason=None,
    block_message=None,
    usage=True,
):
    parts = []
    if thought_text is not None:
        parts.append({"text": thought_text, "thought": True})
    if text != "":
        parts.append({"text": text})
    data = {}
    if candidate:
        candidate_data = {}
        if parts:
            candidate_data["content"] = {"role": "model", "parts": parts}
        if finish_reason is not None:
            candidate_data["finishReason"] = finish_reason
        data["candidates"] = [candidate_data]
    if block_reason is not None:
        feedback = {"blockReason": block_reason}
        if block_message is not None:
            feedback["blockReasonMessage"] = block_message
        data["promptFeedback"] = feedback
    if usage:
        data["usageMetadata"] = _usage(
            prompt=prompt,
            candidates=candidates,
            cached=cached,
            thoughts=thoughts,
            total=total,
            tool=tool,
        )
    return types.GenerateContentResponse.model_validate(data)


def _embed_response(values, prompt_tokens=4):
    data = {"embeddings": [{"values": value} for value in values]}
    if prompt_tokens is not None:
        data["usageMetadata"] = {"promptTokenCount": prompt_tokens}
    return types.EmbedContentResponse.model_validate(data)


def _embedding_texts(contents):
    assert all(isinstance(content, types.Content) for content in contents)
    return [[part.text for part in content.parts] for content in contents]


def _api_error(status: int, message: str, *, error_cls=ClientError):
    body = {"error": {"code": status, "message": message, "status": "INVALID_ARGUMENT"}}
    response = httpx.Response(
        status,
        json=body,
        request=httpx.Request("POST", "https://gemini.example.com/v1beta/models/x:generateContent"),
    )
    return error_cls(status, body, response)


def _mock_async_client(monkeypatch, handler):
    real_async_client = httpx.AsyncClient
    seen: list[dict] = []

    def factory(**kwargs):
        seen.append(kwargs)
        return real_async_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(gemini_sdk.httpx, "AsyncClient", factory)
    return seen


# Shared client, URL, error and content helpers


@pytest.mark.parametrize(
    ("api_key", "api_base"),
    [
        ("customer-key", "   "),
        ("   ", "https://customer.example.com/v1beta"),
        (None, "https://customer.example.com/v1beta"),
        ("customer-key", None),
    ],
)
def test_validate_byok_credentials_rejects_blank_values(api_key, api_base):
    with pytest.raises(HTTPException) as error:
        gemini_sdk.validate_byok_credentials(api_key, api_base)
    assert error.value.status_code == 400
    assert error.value.detail == "Invalid BYOK credentials"


def test_validate_byok_credentials_strips_surrounding_whitespace():
    assert gemini_sdk.validate_byok_credentials(" key ", " https://customer.example.com/v1beta ") == (
        "key",
        "https://customer.example.com/v1beta",
    )


def test_split_base_url_accepts_rest_suffixes_and_keeps_custom_prefixes():
    assert gemini_sdk.split_base_url("https://generativelanguage.googleapis.com/v1beta/") == (
        "https://generativelanguage.googleapis.com",
        "v1beta",
    )
    assert gemini_sdk.split_base_url("https://proxy.example.com/gemini/v1alpha") == (
        "https://proxy.example.com/gemini",
        "v1alpha",
    )
    assert gemini_sdk.split_base_url("https://proxy.example.com/v1") == (
        "https://proxy.example.com",
        "v1",
    )
    assert gemini_sdk.split_base_url("https://proxy.example.com/custom") == (
        "https://proxy.example.com/custom",
        "v1beta",
    )
    assert gemini_sdk.split_base_url(None) == (
        settings.GEMINI_API_URL.removesuffix("/v1beta"),
        "v1beta",
    )


def test_client_uses_explicit_url_version_timeout_no_redirects_and_no_env_fallback(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "env-key")
    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://env.example.com")
    monkeypatch.setenv("GOOGLE_GENAI_API_VERSION", "v1")

    with pytest.raises(ValueError, match="API key"):
        build_client("", "https://customer.example.com/v1beta", GENERATION_TIMEOUT_SECONDS)

    client = build_client(KEY, "https://customer.example.com/v1beta", GENERATION_TIMEOUT_SECONDS)
    try:
        options = client._api_client._http_options
        http_client = client._gemini_http_client
        assert options.base_url == "https://customer.example.com"
        assert options.api_version == "v1beta"
        assert options.timeout == 600000
        assert options.headers["x-goog-api-key"] == KEY
        assert client._api_client.vertexai is False
        assert http_client.follow_redirects is False
        assert http_client.timeout == httpx.Timeout(GENERATION_TIMEOUT_SECONDS)
    finally:
        _run(gemini_sdk.close_client(client))
    assert client._gemini_http_client.is_closed


def test_client_sends_key_to_custom_host_and_does_not_follow_redirect_or_retry_errors(monkeypatch):
    real_async_client = httpx.AsyncClient
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith(":generateContent"):
            return httpx.Response(
                302,
                headers={"Location": "https://target.example.com/v1beta/models/x:generateContent"},
                request=request,
            )
        return httpx.Response(200, json={}, request=request)

    seen = _mock_async_client(monkeypatch, handler)

    async def call_redirect():
        client = build_client(KEY, "https://customer.example.com/v1beta", GENERATION_TIMEOUT_SECONDS)
        try:
            with pytest.raises(GoogleAPIError) as error:
                await client.aio.models.generate_content(model="gemini-2.5-flash", contents="hi")
            return error.value
        finally:
            await gemini_sdk.close_client(client)

    error = _run(call_redirect())
    assert [str(request.url) for request in requests] == [
        "https://customer.example.com/v1beta/models/gemini-2.5-flash:generateContent"
    ]
    assert requests[0].headers["x-goog-api-key"] == KEY
    assert seen[0]["follow_redirects"] is False
    assert error.code == 302
    assert readable_error(error, KEY) == "Error code: 302"

    requests.clear()

    def failing_handler(request):
        requests.append(request)
        return httpx.Response(
            500,
            json={"error": {"code": 500, "message": "upstream unavailable", "status": "INTERNAL"}},
            request=request,
        )

    monkeypatch.setattr(gemini_sdk.httpx, "AsyncClient", lambda **kwargs: real_async_client(
        transport=httpx.MockTransport(failing_handler), **kwargs
    ))

    async def call_500():
        client = build_client(KEY, "https://customer.example.com/v1beta", GENERATION_TIMEOUT_SECONDS)
        try:
            with pytest.raises(ServerError):
                await client.aio.models.generate_content(model="gemini-2.5-flash", contents="hi")
        finally:
            await gemini_sdk.close_client(client)

    _run(call_500())
    assert len(requests) == 1


def test_error_text_is_one_line_and_never_carries_the_key():
    error = _api_error(401, f"API key not valid: {KEY}\nsecond line")
    result = readable_error(error, KEY)
    assert result == "API key not valid: [hidden] second line"
    assert KEY not in result and "\n" not in result
    assert "\n" not in extract_error_message(error)

    no_response = GoogleAPIError(400, {"error": {"message": f"bad key {KEY}"}})
    assert readable_error(no_response, KEY) == "bad key [hidden]"

    transport = httpx.ConnectError(f"connection failed for {KEY}")
    assert readable_error(transport, KEY) == "connection failed for [hidden]"
    assert one_line(redact_secrets("a\nb", KEY)) == "a b"


def test_parts_from_content_maps_text_images_and_files_to_inline_parts():
    image = "data:image/png;base64,AAAA"
    pdf = "data:application/pdf;base64,JVBERi0="
    parts = gemini_sdk.parts_from_content([
        {"type": "text", "text": "look"},
        {"type": "image_url", "image_url": {"url": image}},
        {"type": "file", "file": {"file_data": pdf, "filename": "a.pdf", "format": "application/pdf"}},
    ])
    assert [part.text for part in parts[:1]] == ["look"]
    assert parts[1].inline_data.mime_type == "image/png"
    assert bytes(parts[1].inline_data.data) == b"\x00\x00\x00"
    assert parts[2].inline_data.mime_type == "application/pdf"
    assert bytes(parts[2].inline_data.data) == b"%PDF-"


def test_embedding_contents_keep_one_sdk_request_per_input_for_multimodal_models(monkeypatch):
    requests: list[tuple[str, dict]] = []

    def handler(request):
        requests.append((str(request.url), json.loads(request.content)))
        return httpx.Response(
            200,
            json={
                "embeddings": [{"values": [0.1]}, {"values": [0.2]}],
                "usageMetadata": {"promptTokenCount": 4},
            },
            request=request,
        )

    _mock_async_client(monkeypatch, handler)

    async def call(model):
        client = build_client(KEY, "https://customer.example.com/v1beta", EMBEDDING_TIMEOUT_SECONDS)
        try:
            await client.aio.models.embed_content(
                model=model,
                contents=gemini_sdk.embedding_contents(["a", "b"]),
            )
        finally:
            await gemini_sdk.close_client(client)

    for model in ("gemini-embedding-001", "gemini-embedding-2-preview"):
        requests.clear()
        _run(call(model))
        url, body = requests[0]
        assert url == f"https://customer.example.com/v1beta/models/{model}:batchEmbedContents"
        assert len(body["requests"]) == 2
        assert [item["content"]["parts"] for item in body["requests"]] == [
            [{"text": "a"}],
            [{"text": "b"}],
        ]


def test_sanitize_response_schema_keeps_sdk_fields_and_drops_unsupported_keywords():
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {"item": {"type": "string", "strict": True}},
        "type": "object",
        "properties": {
            "name": {"type": ["string", "null"], "const": "x", "examples": ["x"]},
            "kind": {"oneOf": [{"type": "string"}, {"type": "number"}], "patternProperties": {}},
            "choice": {
                "anyOf": [
                    {"type": "string", "minLength": 1},
                    {"type": "null"},
                ]
            },
            "ref": {"$ref": "#/$defs/item"},
        },
        "required": ["name"],
        "additionalProperties": False,
        "strict": True,
    }

    assert gemini_sdk.sanitize_response_schema(schema) == {
        "$defs": {"item": {"type": "string"}},
        "type": "object",
        "properties": {
            "name": {"type": "string", "nullable": True},
            "kind": {},
            "choice": {
                "anyOf": [
                    {"type": "string", "minLength": 1},
                    {"type": "null"},
                ]
            },
            "ref": {"$ref": "#/$defs/item"},
        },
        "required": ["name"],
        "additionalProperties": False,
    }


def test_sanitized_strict_schema_serializes_through_real_sdk(monkeypatch):
    bodies: list[dict] = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}]},
            request=request,
        )

    _mock_async_client(monkeypatch, handler)
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "name": {"type": ["string", "null"], "strict": True},
            "kind": {"type": "string", "oneOf": [{"const": "a"}, {"const": "b"}]},
        },
        "required": ["name"],
        "additionalProperties": False,
        "strict": True,
    }

    async def call():
        client = build_client(KEY, "https://customer.example.com/v1beta", GENERATION_TIMEOUT_SECONDS)
        try:
            config = types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=gemini_sdk.sanitize_response_schema(schema),
                automatic_continuation=False,
            )
            await client.aio.models.generate_content(
                model="gemini-2.5-flash",
                contents="hi",
                config=config,
            )
        finally:
            await gemini_sdk.close_client(client)

    _run(call())
    sent = bodies[0]["generationConfig"]["responseSchema"]
    assert "strict" not in sent and "$schema" not in sent
    assert sent["properties"]["name"]["nullable"] is True
    assert "oneOf" not in sent["properties"]["kind"]
    assert sent["properties"]["kind"]["type"] == "STRING"


# Legacy route (/llm/generate, /llm/embeddings)


def _legacy_setup(monkeypatch, client):
    monkeypatch.setattr(legacy_module, "build_client", lambda *_a, **_k: client)
    monkeypatch.setattr(legacy_module, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(legacy_module.CreditManagerService, "has_sufficient_credits", lambda *_a, **_k: True)
    posted: list[list[dict]] = []
    monkeypatch.setattr(
        legacy_module.CreditManagerService,
        "post_credit_usage",
        lambda self, **kwargs: posted.append(kwargs["request"]),
    )
    return (
        legacy_module.GeminiProvider(
            api_url="https://generativelanguage.googleapis.com/v1beta",
            api_key=KEY,
        ),
        posted,
    )


def test_legacy_generate_sends_system_prompt_files_schema_and_records_thoughts_tokens(monkeypatch):
    client = _FakeClient(
        response=_response(
            text="hello",
            prompt=10,
            candidates=4,
            cached=2,
            thoughts=3,
            total=17,
        )
    )
    provider, posted = _legacy_setup(monkeypatch, client)
    request = LLMRequest(
        provider="googlegemini",
        model="gemini-2.5-flash",
        input=[
            {"role": "system", "content": "be brief"},
            {"role": "developer", "content": "stay factual"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "earlier"},
        ],
        files=["data:image/png;base64,AAAA"],
        json_schema={
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {"a": {"type": "string", "strict": True}},
            "strict": True,
        },
        max_output_tokens=50,
        ref_type="Agent",
        ref_id="agent-1",
        ref_name="Agent",
        action="AgentExecution",
    )

    response = _run(provider.generate_llm_response(request, _user()))

    call = client.generate_calls[0]
    assert call["model"] == "gemini-2.5-flash"
    contents = call["contents"]
    assert [(content.role, content.parts[0].text) for content in contents[:2]] == [
        ("user", "hi"),
        ("model", "earlier"),
    ]
    assert contents[2].parts[0].inline_data.mime_type == "image/png"
    config = call["config"]
    assert config.system_instruction == "be brief\n\nstay factual"
    assert config.response_mime_type == "application/json"
    assert config.response_schema == {"type": "object", "properties": {"a": {"type": "string"}}}
    assert config.max_output_tokens == 50
    assert config.automatic_continuation is False
    assert config.temperature is None and config.top_p is None
    assert (response.output, response.status, response.finish_reason) == ("hello", "completed", "stop")
    assert (
        response.input_tokens,
        response.output_tokens,
        response.input_cached_tokens,
        response.output_reasoning_tokens,
    ) == (10, 4, 2, 3)
    assert [entry["ServiceType"] for entry in posted[0]] == [
        "Gemini25FlashInput",
        "Gemini25FlashCached",
        "Gemini25FlashOutput",
    ]
    assert client.closed and client.closed_sync


def test_legacy_generate_hides_thought_text(monkeypatch):
    client = _FakeClient(response=_response(text="answer", thought_text="internal thinking", thoughts=7))
    provider, _ = _legacy_setup(monkeypatch, client)

    result = _run(provider.generate_llm_response(
        LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))

    assert result.output == "answer"
    assert result.output_reasoning_tokens == 7


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    ("rule", "field"),
    [
        ("const", {"type": "string", "const": "a"}),
        ("oneOf", {"oneOf": [{"type": "string"}, {"type": "number"}]}),
        ("enum", {"type": "integer", "enum": [1, 2]}),
    ],
)
def test_legacy_schema_rule_gemini_cannot_express_fails_before_any_call(monkeypatch, stream, rule, field):
    client = _FakeClient(response=_response())
    provider, posted = _legacy_setup(monkeypatch, client)
    request = LLMRequest(
        provider="googlegemini",
        model="gemini-2.5-flash",
        input="hi",
        json_schema={"type": "object", "properties": {"a": field}, "strict": True},
        stream=stream,
    )

    async def run():
        if not stream:
            return (await provider.generate_llm_response(request, _user())).model_dump()
        return json.loads([frame async for frame in provider.stream_llm_response(request, "job-1", _user())][-1])

    result = _run(run())

    assert result["status"] == "failed"
    assert result["error"] == f"Gemini does not support these JSON schema rules: {rule}"
    assert client.generate_calls == [] and client.stream_calls == [] and posted == []


def test_legacy_json_output_returns_parsed_json_and_sets_mime_type(monkeypatch):
    client = _FakeClient(response=_response(text='```json\n{"a": 1}\n```'))
    provider, _ = _legacy_setup(monkeypatch, client)

    response = _run(provider.generate_llm_response(
        LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi", is_json_output=True),
        _user(),
    ))

    config = client.generate_calls[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_schema is None
    assert config.response_json_schema is None
    assert response.output == {"a": 1}


@pytest.mark.parametrize(
    ("finish", "status", "finish_reason"),
    [
        ("STOP", "completed", "stop"),
        ("MAX_TOKENS", "incomplete", "max_output_tokens"),
        ("SAFETY", "content_filter", "content_filter"),
        ("RECITATION", "content_filter", "content_filter"),
        ("OTHER", "failed", "error"),
        ("MALFORMED_FUNCTION_CALL", "failed", "error"),
    ],
)
def test_legacy_finish_reasons_keep_the_existing_mapping(monkeypatch, finish, status, finish_reason):
    client = _FakeClient(response=_response(text="", finish_reason=finish, prompt=0, candidates=0, total=0))
    provider, _ = _legacy_setup(monkeypatch, client)

    result = _run(provider.generate_llm_response(
        LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))

    assert (result.status, result.finish_reason) == (status, finish_reason)


def test_legacy_blocked_prompt_without_candidates_returns_a_readable_failure(monkeypatch):
    client = _FakeClient(
        response=_response(
            candidate=False,
            block_reason="SAFETY",
            block_message="The prompt was blocked for safety.\nTry another prompt.",
            prompt=3,
            candidates=0,
        )
    )
    provider, posted = _legacy_setup(monkeypatch, client)

    result = _run(provider.generate_llm_response(
        LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi", stream=False),
        _user(),
    ))

    assert (result.status, result.finish_reason, result.output) == ("failed", "error", "")
    assert result.error == "The prompt was blocked for safety. Try another prompt."
    assert posted == [] and client.closed


def test_legacy_generate_failure_is_a_failed_response_without_the_key(monkeypatch):
    client = _FakeClient(error=_api_error(401, f"API key not valid: {KEY}\nsecond line"))
    provider, _ = _legacy_setup(monkeypatch, client)

    result = _run(provider.generate_llm_response(
        LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))

    assert (result.status, result.finish_reason) == ("failed", "error")
    assert "API key not valid" in result.error
    assert KEY not in result.error and "\n" not in result.error


def test_legacy_stream_yields_text_only_filters_thoughts_and_records_final_usage(monkeypatch):
    events = [
        _response(text="a", finish_reason=None, thought_text="hidden", prompt=10, candidates=1, total=11),
        _response(text="b", finish_reason="STOP", prompt=10, candidates=2, cached=1, thoughts=3, total=15),
    ]
    client = _FakeClient(events=events)
    provider, _ = _legacy_setup(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(
            LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi", stream=True),
            "job-1",
            _user(),
        )))
    finally:
        active_llm_jobs.pop("job-1", None)

    assert [json.loads(frame).get("output") for frame in frames] == ["a", "b", "ab"]
    final = json.loads(frames[-1])
    assert (final["status"], final["finish_reason"]) == ("completed", "stop")
    assert (
        final["input_tokens"],
        final["output_tokens"],
        final["input_cached_tokens"],
        final["output_reasoning_tokens"],
    ) == (10, 2, 1, 3)
    assert all("hidden" not in frame for frame in frames)
    assert client.closed and client.streams[0].closed


def test_legacy_stream_blocked_prompt_without_candidates_returns_a_readable_failure(monkeypatch):
    client = _FakeClient(events=[
        _response(
            candidate=False,
            block_reason="SAFETY",
            block_message="The prompt was blocked for safety.\nTry another prompt.",
            prompt=3,
            candidates=0,
            total=3,
        )
    ])
    provider, posted = _legacy_setup(monkeypatch, client)
    active_llm_jobs["job-1"] = object()
    try:
        frames = _run(_collect(provider.stream_llm_response(
            LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi", stream=True),
            "job-1",
            _user(),
        )))
    finally:
        active_llm_jobs.pop("job-1", None)

    assert len(frames) == 1
    final = json.loads(frames[0])
    assert (final["status"], final["finish_reason"], final["output"]) == ("failed", "error", "")
    assert final["error"] == "The prompt was blocked for safety. Try another prompt."
    assert posted == [] and client.closed and client.streams[0].closed


def test_legacy_stream_stops_and_closes_on_cancel(monkeypatch):
    client = _FakeClient(events=[
        _response(text="a", finish_reason=None),
        _response(text="b", finish_reason=None),
        _response(text="c", finish_reason="STOP"),
    ])
    provider, posted = _legacy_setup(monkeypatch, client)
    active_llm_jobs["job-1"] = object()

    async def run():
        generator = provider.stream_llm_response(
            LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi", stream=True),
            "job-1",
            _user(),
        )
        first = await generator.__anext__()
        active_llm_jobs.pop("job-1", None)
        rest = []
        try:
            while True:
                rest.append(await generator.__anext__())
        except StopAsyncIteration:
            pass
        return first, rest

    try:
        first, rest = _run(run())
    finally:
        active_llm_jobs.pop("job-1", None)

    assert json.loads(first)["output"] == "a"
    assert rest == []
    assert posted == [[{
        "ServiceType": "Gemini25FlashInput",
        "ConsumedUnit": 10,
        "RefType": "",
        "RefId": "",
        "RefName": "",
        "Action": "",
        "TriggeredByAgent": "",
        "SpaceId": "space-1",
    }, {
        "ServiceType": "Gemini25FlashOutput",
        "ConsumedUnit": 4,
        "RefType": "",
        "RefId": "",
        "RefName": "",
        "Action": "",
        "TriggeredByAgent": "",
        "SpaceId": "space-1",
    }]]
    assert client.closed and client.streams[0].closed


def test_legacy_byok_credentials_are_bound_to_model_and_capability(monkeypatch):
    client = _FakeClient(response=_response(cached=2))
    provider = legacy_module.GeminiProvider(
        api_url="https://generativelanguage.googleapis.com/v1beta",
        api_key=KEY,
    )
    lookups = []

    def fake_vault(self, credential, jwt=None, **kwargs):
        lookups.append({"credential": credential, **kwargs})
        return {"data": {"ApiKey": "customer-key", "Host": "https://customer.example.com/v1beta"}}

    monkeypatch.setattr(legacy_module.VaultCredentialManager, "get_vault_credential_secret_by_name", fake_vault)
    monkeypatch.setattr(legacy_module, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(legacy_module, "resolve_credential_name", lambda *_a, **_k: "My Gemini Key")
    monkeypatch.setattr(legacy_module.CreditManagerService, "has_sufficient_credits", lambda *_a, **_k: True)
    monkeypatch.setattr(legacy_module.CreditManagerService, "post_credit_usage", lambda self, **kw: None)
    byok_posts = []
    monkeypatch.setattr(
        legacy_module.ByokUsageManager,
        "post_byok_usage",
        lambda self, **kwargs: byok_posts.append(kwargs["request"]),
    )
    built = []

    def fake_build(api_key, base_url, timeout):
        built.append((api_key, base_url, timeout))
        return client

    monkeypatch.setattr(legacy_module, "build_client", fake_build)

    response = _run(provider.generate_llm_response(
        LLMRequest(
            provider="googlegemini",
            model="gemini-2.5-flash",
            input="hi",
            credential_name="my-gemini",
            ref_type="Agent",
            ref_id="agent-1",
            ref_name="Agent",
            action="AgentExecution",
        ),
        _user(),
    ))

    assert lookups[0]["credential"] == "my-gemini"
    assert lookups[0]["provider"] == "googlegemini"
    assert lookups[0]["model"] == "gemini-2.5-flash"
    assert lookups[0]["capability"] == "text"
    assert lookups[0]["model_call"] is True
    assert built == [("customer-key", "https://customer.example.com/v1beta", GENERATION_TIMEOUT_SECONDS)]
    assert response.status == "completed"
    assert {entry["ServiceType"] for entry in byok_posts[0]} == {
        "Gemini25FlashInput",
        "Gemini25FlashCached",
        "Gemini25FlashOutput",
    }
    assert {entry["CredentialName"] for entry in byok_posts[0]} == {"My Gemini Key"}
    assert provider.api_key == KEY
    assert provider.api_url == "https://generativelanguage.googleapis.com/v1beta"


def test_legacy_missing_byok_credentials_and_insufficient_credits_are_400(monkeypatch):
    client = _FakeClient(response=_response())
    built = []
    monkeypatch.setattr(legacy_module, "build_client", lambda *_a, **_k: built.append(_a) or client)
    monkeypatch.setattr(
        legacy_module.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda self, *_args, **_kwargs: {"data": {"ApiKey": "customer-key"}},
    )
    provider = legacy_module.GeminiProvider(api_url="https://generativelanguage.googleapis.com/v1beta", api_key=KEY)

    with pytest.raises(HTTPException) as error:
        _run(provider.generate_llm_response(
            LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi", credential_name="my-gemini"),
            _user(),
        ))
    assert error.value.status_code == 400
    assert error.value.detail == "Invalid BYOK credentials"
    assert built == []

    monkeypatch.setattr(legacy_module.CreditManagerService, "has_sufficient_credits", lambda *_a, **_k: False)
    with pytest.raises(HTTPException) as error:
        _run(provider.generate_llm_response(
            LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi"),
            _user(),
        ))
    assert error.value.status_code == 400
    assert error.value.detail == "Insufficient credits"
    assert built == []


@pytest.mark.parametrize(
    "data",
    [
        {"ApiKey": "customer-key", "Host": "   "},
        {"ApiKey": "customer-key", "Host": "", "Url": "   "},
        {"ApiKey": "   ", "Host": "https://customer.example.com/v1beta"},
    ],
)
def test_legacy_whitespace_byok_credentials_are_rejected_before_any_call(monkeypatch, data):
    built = []
    monkeypatch.setattr(legacy_module, "build_client", lambda *_a, **_k: built.append(_a))
    monkeypatch.setattr(
        legacy_module.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda self, *_args, **_kwargs: {"data": data},
    )
    provider = legacy_module.GeminiProvider(api_url="https://generativelanguage.googleapis.com/v1beta", api_key=KEY)

    with pytest.raises(HTTPException) as error:
        _run(provider.generate_llm_response(
            LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi", credential_name="my-gemini"),
            _user(),
        ))

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid BYOK credentials"
    assert built == []


def test_legacy_fixed_credits_skip_usage_posting(monkeypatch):
    client = _FakeClient(response=_response())
    provider, posted = _legacy_setup(monkeypatch, client)
    monkeypatch.setattr(legacy_module, "agent_has_fixed_credits", lambda *_a: True)

    result = _run(provider.generate_llm_response(
        LLMRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))

    assert result.status == "completed"
    assert posted == []


def test_legacy_embeddings_use_the_sdk_ignore_dimensions_and_record_usage(monkeypatch):
    client = _FakeClient(embed_response=_embed_response([[0.1, 0.2], [0.3, 0.4]], prompt_tokens=6))
    provider, posted = _legacy_setup(monkeypatch, client)
    request = SimpleNamespace(
        provider="googlegemini",
        model="gemini-embedding-001",
        input=["a", "b"],
        dimensions=256,
        encoding_format="float",
        credential_name=None,
        reference_type="KnowledgeBase",
        reference_id="kb-1",
        reference_name="KB",
        action="Ingestion",
    )

    response = _run(provider.generate_embeddings(request, _user()))

    assert client.embed_calls[0]["model"] == "gemini-embedding-001"
    assert _embedding_texts(client.embed_calls[0]["contents"]) == [["a"], ["b"]]
    assert response.embeddings == [[0.1, 0.2], [0.3, 0.4]]
    assert response.input_tokens == 6 and response.status == "completed"
    assert response.credential_name is None
    assert posted == [[{
        "ServiceType": "GeminiEmbeddingV1",
        "ConsumedUnit": 6,
        "RefType": "KnowledgeBase",
        "RefId": "kb-1",
        "RefName": "KB",
        "Action": "Ingestion",
        "TriggeredByAgent": None,
        "SpaceId": "space-1",
    }]]

    single_client = _FakeClient(embed_response=_embed_response([[0.5]], prompt_tokens=2))
    single_provider, _ = _legacy_setup(monkeypatch, single_client)
    single_request = SimpleNamespace(
        provider="googlegemini",
        model="gemini-embedding-001",
        input="one",
        dimensions=256,
        encoding_format="float",
        credential_name=None,
        reference_type="",
        reference_id=None,
        reference_name=None,
        action="Search",
    )
    _run(single_provider.generate_embeddings(single_request, _user()))
    assert single_client.embed_calls[0]["model"] == "gemini-embedding-001"
    assert _embedding_texts(single_client.embed_calls[0]["contents"]) == [["one"]]


def test_legacy_embedding_byok_usage_and_errors_are_safe(monkeypatch):
    client = _FakeClient(embed_response=_embed_response([[0.5]], prompt_tokens=4))
    provider = legacy_module.GeminiProvider(
        api_url="https://generativelanguage.googleapis.com/v1beta",
        api_key=KEY,
    )
    lookups = []

    def fake_vault(self, credential, jwt=None, **kwargs):
        lookups.append({"credential": credential, **kwargs})
        return {"data": {"ApiKey": "customer-key", "Host": "https://customer.example.com/v1beta"}}

    monkeypatch.setattr(legacy_module.VaultCredentialManager, "get_vault_credential_secret_by_name", fake_vault)
    monkeypatch.setattr(legacy_module, "resolve_credential_name", lambda *_a, **_k: "My Embedding Key")
    byok_posts = []
    monkeypatch.setattr(
        legacy_module.ByokUsageManager,
        "post_byok_usage",
        lambda self, **kwargs: byok_posts.append(kwargs["request"]),
    )
    built = []

    def fake_build(api_key, base_url, timeout):
        built.append((api_key, base_url, timeout))
        return client

    monkeypatch.setattr(legacy_module, "build_client", fake_build)
    request = SimpleNamespace(
        provider="googlegemini",
        model="gemini-embedding-001",
        input="hi",
        dimensions=256,
        encoding_format="float",
        credential_name="my-embedding",
        reference_type="KnowledgeBase",
        reference_id="kb-1",
        reference_name="KB",
        action="Ingestion",
    )

    response = _run(provider.generate_embeddings(request, _user()))

    assert lookups[0]["capability"] == "embedding"
    assert lookups[0]["credential"] == "my-embedding"
    assert built == [("customer-key", "https://customer.example.com/v1beta", EMBEDDING_TIMEOUT_SECONDS)]
    assert byok_posts == [[{
        "ServiceType": "GeminiEmbeddingV1",
        "Provider": "googlegemini",
        "Model": "gemini-embedding-001",
        "ConsumedUnit": 4,
        "UnitType": "Tokens",
        "CredentialName": "My Embedding Key",
        "RefType": "KnowledgeBase",
        "RefId": "kb-1",
        "RefName": "KB",
        "Action": "Ingestion",
        "TriggeredByAgent": None,
        "SpaceId": "space-1",
    }]]
    assert response.credential_name is None

    failing = _FakeClient(error=_api_error(401, f"API key not valid: {KEY}"))
    provider_error, _ = _legacy_setup(monkeypatch, failing)
    result = _run(provider_error.generate_embeddings(
        SimpleNamespace(
            provider="googlegemini",
            model="gemini-embedding-001",
            input="hi",
            dimensions=None,
            encoding_format="float",
            credential_name=None,
            reference_type="",
            reference_id=None,
            reference_name=None,
            action="Search",
        ),
        _user(),
    ))
    assert result.status == "failed" and result.embeddings == []
    assert "API key not valid" in result.error and KEY not in result.error


# v2 route (/v2/llm/generate and /v2/llm/embeddings)


def _resolution(*, platform=False, api_key=KEY, api_base="https://proxy.example.com/v1beta", credential_name="My Key"):
    kwargs = {}
    if api_key is not None:
        kwargs["api_key"] = api_key
    if api_base is not None:
        kwargs["api_base"] = api_base
    return SimpleNamespace(
        kwargs=kwargs,
        uses_platform_credentials=platform,
        credential_name=None if platform else credential_name,
    )


def _v2_setup(
    monkeypatch,
    client,
    *,
    platform=False,
    api_key=KEY,
    api_base="https://proxy.example.com/v1beta",
    credential_name="My Key",
    no_credit_usage=False,
):
    resolution = _resolution(
        platform=platform,
        api_key=api_key,
        api_base=api_base,
        credential_name=credential_name,
    )
    built = []

    def fake_build(api_key, base_url, timeout):
        built.append({"api_key": api_key, "base_url": base_url, "timeout": timeout})
        return client

    monkeypatch.setattr(gemini_sdk, "resolve_credentials", lambda *_a, **_k: resolution)
    monkeypatch.setattr(gemini_sdk, "build_client", fake_build)

    async def litellm_must_not_run(*_a, **_k):
        raise AssertionError("Gemini must not go through LiteLLM")

    monkeypatch.setattr(generation_module.generation_service._litellm, "chat_completion", litellm_must_not_run)
    monkeypatch.setattr(embedding_module.embedding_service._litellm, "embed", litellm_must_not_run)
    for module in (generation_module, embedding_module):
        monkeypatch.setattr(module, "check_sufficient_credits", lambda *_a, **_k: None)
        monkeypatch.setattr(module, "validate_model", lambda *_a, **_k: None)
    monkeypatch.setattr(generation_module, "augment_with_kb_context", _noop)
    monkeypatch.setattr(generation_module, "augment_with_skill_context", _noop)

    usage = []
    monkeypatch.setattr(
        generation_module,
        "_post_credit_usage",
        lambda _r, resp, _u: usage.append(
            ("credit", resp.input_tokens, resp.input_cached_tokens, resp.output_tokens)
        ),
    )
    monkeypatch.setattr(
        generation_module,
        "_post_byok_usage",
        lambda _r, resp, _u: usage.append(
            ("byok", resp.input_tokens, resp.input_cached_tokens, resp.output_tokens)
        ),
    )
    if no_credit_usage:
        monkeypatch.setattr(embedding_module.embedding_service, "_post_credit_usage", lambda *_a: None)
        monkeypatch.setattr(embedding_module.embedding_service, "_post_byok_usage", lambda *_a: None)
    return built, usage


def test_v2_generate_uses_the_resolved_credential_system_prompt_schema_reasoning_and_cached_tokens(monkeypatch):
    client = _FakeClient(
        response=_response(
            text='{"a": 1}',
            prompt=10,
            candidates=4,
            cached=2,
            thoughts=3,
            total=17,
        )
    )
    built, usage = _v2_setup(monkeypatch, client)
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string", "strict": True}},
        "strict": True,
        "additionalProperties": False,
    }
    req = LLMGenerationRequest(
        provider="gemini",
        model="gemini-2.5-flash",
        input=[
            {"role": "system", "content": "be brief"},
            {"role": "developer", "content": "dev rule"},
            {"role": "user", "content": "hi"},
        ],
        json_schema=schema,
        max_output_tokens=20,
        stop="END",
        seed=7,
        reasoning_effort="minimal",
        credential_name="my-key",
    )

    response = _run(generation_module.generation_service.generate(req, _user()))

    assert built == [{"api_key": KEY, "base_url": "https://proxy.example.com/v1beta", "timeout": GENERATION_TIMEOUT_SECONDS}]
    call = client.generate_calls[0]
    config = call["config"]
    assert call["model"] == "gemini-2.5-flash"
    assert call["contents"][0].role == "user"
    assert call["contents"][0].parts[0].text == "hi"
    assert config.system_instruction == "be brief\n\ndev rule"
    assert config.max_output_tokens == 20
    assert config.stop_sequences == ["END"]
    assert config.seed == 7
    assert config.thinking_config.thinking_budget == 1
    assert config.thinking_config.include_thoughts is True
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "additionalProperties": False,
    }
    assert config.response_schema is None
    assert config.automatic_continuation is False
    assert (response.output, response.status, response.finish_reason) == ('{"a": 1}', "completed", "stop")
    assert (response.input_tokens, response.input_cached_tokens, response.output_tokens) == (10, 2, 7)
    assert response.credential_name == "My Key"
    assert usage == [
        ("credit", 10, 2, 7),
        ("byok", 10, 2, 7),
    ]
    assert client.closed and client.closed_sync


def test_v2_generate_json_output_sets_only_mime_type_and_returns_model_text(monkeypatch):
    client = _FakeClient(response=_response(text='{"a": 1}'))
    _v2_setup(monkeypatch, client)

    response = _run(generation_module.generation_service.generate(
        LLMGenerationRequest(
            provider="gemini",
            model="gemini-2.5-flash",
            input="hi",
            is_json_output=True,
        ),
        _user(),
    ))

    config = client.generate_calls[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_schema is None
    assert config.response_json_schema is None
    assert response.output == '{"a": 1}'


def test_v2_adapters_resolve_the_normalized_provider_model_and_capability(monkeypatch):
    resolutions = []
    built = []

    def fake_resolve(provider, credential_name, user, *, model, capability):
        resolutions.append((provider, credential_name, model, capability))
        if capability == "embedding":
            return _resolution(platform=True, api_base=settings.GEMINI_API_URL)
        return _resolution(platform=True, api_base=settings.GEMINI_API_URL)

    monkeypatch.setattr(gemini_sdk, "resolve_credentials", fake_resolve)

    def fake_build(api_key, base_url, timeout):
        kind = "text" if timeout == GENERATION_TIMEOUT_SECONDS else "embedding"
        built.append((kind, api_key, base_url, timeout))
        if kind == "text":
            return _FakeClient(response=_response())
        return _FakeClient(embed_response=_embed_response([[0.1]], prompt_tokens=2))

    monkeypatch.setattr(gemini_sdk, "build_client", fake_build)

    async def litellm_must_not_run(*_a, **_k):
        raise AssertionError("Gemini must not go through LiteLLM")

    monkeypatch.setattr(generation_module.generation_service._litellm, "chat_completion", litellm_must_not_run)
    monkeypatch.setattr(embedding_module.embedding_service._litellm, "embed", litellm_must_not_run)
    for module in (generation_module, embedding_module):
        monkeypatch.setattr(module, "check_sufficient_credits", lambda *_a, **_k: None)
        monkeypatch.setattr(module, "validate_model", lambda *_a, **_k: None)
    monkeypatch.setattr(generation_module, "augment_with_kb_context", _noop)
    monkeypatch.setattr(generation_module, "augment_with_skill_context", _noop)
    monkeypatch.setattr(generation_module, "_post_credit_usage", lambda *_a: None)
    monkeypatch.setattr(generation_module, "_post_byok_usage", lambda *_a: None)
    monkeypatch.setattr(embedding_module.embedding_service, "_post_credit_usage", lambda *_a: None)
    monkeypatch.setattr(embedding_module.embedding_service, "_post_byok_usage", lambda *_a: None)

    _run(generation_module.generation_service.generate(
        LLMGenerationRequest(provider="googlegemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))
    _run(embedding_module.embedding_service.embed(
        EmbeddingRequest(provider="google", model="gemini-embedding-001", input="hi"),
        _user(),
    ))

    assert resolutions == [
        ("gemini", None, "gemini-2.5-flash", "text"),
        ("gemini", None, "gemini-embedding-001", "embedding"),
    ]
    assert built == [
        ("text", KEY, settings.GEMINI_API_URL, GENERATION_TIMEOUT_SECONDS),
        ("embedding", KEY, settings.GEMINI_API_URL, EMBEDDING_TIMEOUT_SECONDS),
    ]


def test_v2_platform_records_credit_and_byok_never_records_platform_credit(monkeypatch):
    captured = []
    monkeypatch.setattr(generation_module, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(generation_module, "resolve_credential_name", lambda *_a, **_k: "My Key")
    monkeypatch.setattr(
        generation_module,
        "post_platform_credit_usage",
        lambda provider, entries, token: captured.append(("platform", entries)),
    )
    monkeypatch.setattr(
        generation_module,
        "post_byok_usage",
        lambda provider, entries, token: captured.append(("byok", entries)),
    )
    real_credit, real_byok = generation_module._post_credit_usage, generation_module._post_byok_usage

    platform_client = _FakeClient(response=_response(prompt=10, candidates=4, cached=2, total=16))
    _v2_setup(monkeypatch, platform_client, platform=True, api_base=settings.GEMINI_API_URL)
    monkeypatch.setattr(generation_module, "_post_credit_usage", real_credit)
    monkeypatch.setattr(generation_module, "_post_byok_usage", real_byok)
    platform_response = _run(generation_module.generation_service.generate(
        LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))

    byok_client = _FakeClient(response=_response(prompt=10, candidates=4, cached=2, total=16))
    _v2_setup(monkeypatch, byok_client)
    monkeypatch.setattr(generation_module, "_post_credit_usage", real_credit)
    monkeypatch.setattr(generation_module, "_post_byok_usage", real_byok)
    byok_response = _run(generation_module.generation_service.generate(
        LLMGenerationRequest(
            provider="gemini",
            model="gemini-2.5-flash",
            input="hi",
            credential_name="my-key",
            ref_type="Agent",
            ref_id="agent-1",
            ref_name="Agent",
            action="AgentExecution",
        ),
        _user(),
    ))

    assert platform_response.credential_name is None
    assert byok_response.credential_name == "My Key"
    assert [kind for kind, _entries in captured] == ["platform", "byok"]
    platform_entries, byok_entries = captured[0][1], captured[1][1]
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in platform_entries] == [
        ("Gemini25FlashInput", 10),
        ("Gemini25FlashCached", 2),
        ("Gemini25FlashOutput", 4),
    ]
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in byok_entries] == [
        ("Gemini25FlashInput", 10),
        ("Gemini25FlashCached", 2),
        ("Gemini25FlashOutput", 4),
    ]
    assert byok_entries[0]["CredentialName"] == "My Key"


def test_v2_generate_keeps_thoughts_out_of_output_when_candidate_count_already_includes_them(monkeypatch):
    client = _FakeClient(
        response=_response(
            text="hello",
            thought_text="hidden",
            prompt=10,
            candidates=4,
            thoughts=3,
            total=14,
        )
    )
    _v2_setup(monkeypatch, client)

    response = _run(generation_module.generation_service.generate(
        LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))

    assert response.output == "hello"
    assert response.output_tokens == 4


@pytest.mark.parametrize("stream", [False, True])
def test_v2_system_only_request_sends_a_blank_user_turn(monkeypatch, stream):
    client = _FakeClient(response=_response(), events=[_response()])
    _v2_setup(monkeypatch, client)
    request = LLMGenerationRequest(
        provider="gemini",
        model="gemini-2.5-flash",
        input=[{"role": "system", "content": "be brief"}],
        stream=stream,
    )

    async def run():
        if not stream:
            await generation_module.generation_service.generate(request, _user())
            return
        _, events = await generation_module.generation_service.start_streaming(request, _user())
        async for _frame in events:
            pass

    _run(run())

    call = (client.stream_calls if stream else client.generate_calls)[0]
    assert [(content.role, [part.text for part in content.parts]) for content in call["contents"]] == [("user", [" "])]
    assert call["config"].system_instruction == "be brief"


def test_v2_generate_maps_files_to_inline_parts(monkeypatch):
    client = _FakeClient(response=_response())
    _v2_setup(monkeypatch, client, platform=True, api_base=settings.GEMINI_API_URL)
    req = LLMGenerationRequest(
        provider="gemini",
        model="gemini-2.5-flash",
        input="look",
        files=["data:image/png;base64,AAAA", "data:application/pdf;base64,JVBERi0="],
    )

    _run(generation_module.generation_service.generate(req, _user()))

    parts = client.generate_calls[0]["contents"][0].parts
    assert parts[0].text == "look"
    assert [part.inline_data.mime_type for part in parts[1:]] == ["image/png", "application/pdf"]
    assert bytes(parts[1].inline_data.data) == b"\x00\x00\x00"
    assert bytes(parts[2].inline_data.data) == b"%PDF-"


@pytest.mark.parametrize(
    ("finish", "expected_finish", "expected_status"),
    [
        ("STOP", "stop", "completed"),
        ("MAX_TOKENS", "length", "incomplete"),
        ("SAFETY", "content_filter", "failed"),
        ("RECITATION", "content_filter", "failed"),
        ("OTHER", "content_filter", "failed"),
        ("MALFORMED_FUNCTION_CALL", "stop", "completed"),
    ],
)
def test_v2_generate_maps_finish_reasons_to_openai_style(monkeypatch, finish, expected_finish, expected_status):
    client = _FakeClient(response=_response(text="", finish_reason=finish, prompt=1, candidates=1, total=2))
    _v2_setup(monkeypatch, client)

    response = _run(generation_module.generation_service.generate(
        LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))

    assert (response.finish_reason, response.status) == (expected_finish, expected_status)


def test_v2_blocked_prompt_without_candidates_returns_failed_content_filter(monkeypatch):
    client = _FakeClient(
        response=_response(
            candidate=False,
            block_reason="SAFETY",
            block_message="blocked prompt",
            prompt=3,
            candidates=0,
            total=3,
        )
    )
    _v2_setup(monkeypatch, client)

    response = _run(generation_module.generation_service.generate(
        LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi"),
        _user(),
    ))

    assert (response.output, response.status, response.finish_reason) == ("", "failed", "content_filter")
    assert response.input_tokens == 3


def test_v2_old_model_uses_response_schema_and_removes_additional_properties(monkeypatch):
    client = _FakeClient(response=_response())
    _v2_setup(monkeypatch, client)

    _run(generation_module.generation_service.generate(
        LLMGenerationRequest(
            provider="gemini",
            model="gemini-1.5-pro",
            input="hi",
            json_schema={
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "properties": {"a": {"type": "string", "strict": True}},
                "additionalProperties": False,
                "strict": True,
            },
        ),
        _user(),
    ))

    config = client.generate_calls[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema is None
    assert config.response_schema == {"type": "object", "properties": {"a": {"type": "string"}}}


@pytest.mark.parametrize(
    ("model", "effort", "budget", "level", "include"),
    [
        ("gemini-2.5-flash", "minimal", 1, None, True),
        ("gemini-2.5-flash-lite", "minimal", 512, None, True),
        ("gemini-2.5-flash", "low", 1024, None, True),
        ("gemini-2.5-flash", "medium", 2048, None, True),
        ("gemini-2.5-flash", "high", 4096, None, True),
        ("gemini-2.5-flash", "disable", 0, None, False),
        ("gemini-2.5-flash", "none", 0, None, False),
        ("gemini-3.1-flash-lite", "minimal", None, "MINIMAL", True),
        ("gemini-3.1-flash-lite", "high", None, "HIGH", True),
        ("gemini-3.1-flash-lite", "disable", None, "MINIMAL", False),
        ("gemini-3.7-flash", "minimal", None, "LOW", True),
        ("gemini-3.7-flash", "disable", None, "LOW", False),
        ("gemini-3.7-flash", "none", None, "LOW", False),
        ("gemini-3.8-flash", "minimal", None, "LOW", True),
        ("gemini-3.8-flash", "disable", None, "LOW", False),
        ("gemini-3.8-flash", "none", None, "LOW", False),
        ("gemini-3-pro-preview", "minimal", None, "LOW", True),
    ],
)
def test_v2_reasoning_effort_matches_the_existing_gemini_mapping(model, effort, budget, level, include):
    config = gemini_text._thinking_config(model, effort)
    if budget is not None:
        assert config.thinking_budget == budget
        assert config.thinking_level is None
    else:
        assert config.thinking_level == types.ThinkingLevel(level)
        assert config.thinking_budget is None
    assert config.include_thoughts is include


def test_v2_generate_failure_is_a_502_with_the_provider_message_and_no_key(monkeypatch):
    client = _FakeClient(error=_api_error(429, f"Rate limit reached for {KEY}\nretry later"))
    _v2_setup(monkeypatch, client)

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(
            LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi"),
            _user(),
        ))

    assert error.value.status_code == 502
    assert "Rate limit reached" in error.value.detail
    assert KEY not in error.value.detail and "\n" not in error.value.detail
    assert client.closed


def test_v2_missing_byok_host_is_rejected_before_any_call(monkeypatch):
    client = _FakeClient(response=_response())
    built, _ = _v2_setup(monkeypatch, client, api_base=None)

    with pytest.raises(HTTPException) as error:
        _run(generation_module.generation_service.generate(
            LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi", credential_name="my-key"),
            _user(),
        ))

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid BYOK credentials"
    assert built == []
    assert client.generate_calls == []


def test_v2_stream_emits_text_deltas_and_final_counts_and_closes(monkeypatch):
    events = [
        _response(text="a", finish_reason=None, prompt=10, candidates=1, cached=2, total=11),
        _response(
            text="b",
            thought_text="hidden",
            finish_reason="STOP",
            prompt=10,
            candidates=4,
            cached=2,
            thoughts=3,
            total=17,
        ),
    ]
    client = _FakeClient(events=events)
    _, usage = _v2_setup(monkeypatch, client)
    req = LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi", stream=True)

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(req, _user())
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert [frame["output"] for frame in frames] == ["a", "b", "ab"]
    assert (frames[-1]["status"], frames[-1]["finish_reason"]) == ("completed", "stop")
    assert (
        frames[-1]["input_tokens"],
        frames[-1]["input_cached_tokens"],
        frames[-1]["output_tokens"],
    ) == (10, 2, 7)
    assert all("hidden" not in frame["output"] for frame in frames)
    assert client.streams[0].closed and client.closed
    assert usage == [("byok", 10, 2, 7)]


def test_v2_stream_stop_closes_the_gemini_stream_at_once(monkeypatch):
    client = _FakeClient(events=[
        _response(text="a", finish_reason=None),
        _response(text="b", finish_reason="STOP"),
    ])
    _v2_setup(monkeypatch, client)
    monkeypatch.setattr(generation_module.v2_job_manager, "is_active", lambda _job: False)

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(
            LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi", stream=True),
            _user(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert frames[-1]["status"] == "cancelled"
    assert client.streams[0].closed and client.closed


def test_v2_stream_error_frame_is_redacted_and_closes(monkeypatch):
    client = _FakeClient(
        events=[_response(text="a", finish_reason=None)],
        stream_error=httpx.ConnectError(f"connection failed for {KEY}"),
    )
    _v2_setup(monkeypatch, client)

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(
            LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi", stream=True),
            _user(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert frames[0]["output"] == "a"
    assert "connection failed" in frames[-1]["error"]
    assert KEY not in frames[-1]["error"] and "\n" not in frames[-1]["error"]
    assert client.streams[0].closed and client.closed


def test_v2_stream_blocked_prompt_without_candidates_fails_with_content_filter(monkeypatch):
    client = _FakeClient(events=[
        _response(
            candidate=False,
            block_reason="SAFETY",
            block_message="blocked prompt",
            prompt=3,
            candidates=0,
            total=3,
        )
    ])
    _v2_setup(monkeypatch, client)

    async def run():
        _, frames = await generation_module.generation_service.start_streaming(
            LLMGenerationRequest(provider="gemini", model="gemini-2.5-flash", input="hi", stream=True),
            _user(),
        )
        return [json.loads(frame) async for frame in frames]

    frames = _run(run())

    assert (frames[-1]["status"], frames[-1]["finish_reason"]) == ("failed", "content_filter")
    assert frames[-1]["input_tokens"] == 3


def test_v2_usage_records_cache_line_for_platform_and_byok(monkeypatch):
    captured = []
    monkeypatch.setattr(generation_module, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(generation_module, "resolve_credential_name", lambda *_a, **_k: "My Key")
    monkeypatch.setattr(
        generation_module,
        "post_platform_credit_usage",
        lambda _provider, entries, _token: captured.append(("platform", entries)),
    )
    monkeypatch.setattr(
        generation_module,
        "post_byok_usage",
        lambda _provider, entries, _token: captured.append(("byok", entries)),
    )
    request = LLMGenerationRequest(
        provider="gemini",
        model="gemini-2.5-flash",
        input="hi",
        ref_type="Agent",
        ref_id="agent-1",
        ref_name="Agent",
        action="AgentExecution",
    )
    response = LLMGenerationResponse(
        provider="gemini",
        model="gemini-2.5-flash",
        output="hi",
        input_tokens=11,
        input_cached_tokens=3,
        output_tokens=7,
    )

    generation_module._post_credit_usage(request, response, _user())
    generation_module._post_byok_usage(request.model_copy(update={"credential_name": "my-key"}), response, _user())

    platform_entries = next(entries for kind, entries in captured if kind == "platform")
    byok_entries = next(entries for kind, entries in captured if kind == "byok")
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in platform_entries] == [
        ("Gemini25FlashInput", 11),
        ("Gemini25FlashCached", 3),
        ("Gemini25FlashOutput", 7),
    ]
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in byok_entries] == [
        ("Gemini25FlashInput", 11),
        ("Gemini25FlashCached", 3),
        ("Gemini25FlashOutput", 7),
    ]
    assert byok_entries[1]["CredentialName"] == "My Key"


def test_v2_embeddings_use_the_sdk_with_dimensions_and_return_tokens(monkeypatch):
    client = _FakeClient(embed_response=_embed_response([[0.5, 0.6], [0.7]], prompt_tokens=6))
    built, _ = _v2_setup(monkeypatch, client, no_credit_usage=True)

    response = _run(embedding_module.embedding_service.embed(
        EmbeddingRequest(
            provider="gemini",
            model="gemini-embedding-001",
            input=["a", "b"],
            dimensions=256,
        ),
        _user(),
    ))

    assert built[0]["timeout"] == EMBEDDING_TIMEOUT_SECONDS
    call = client.embed_calls[0]
    assert call["model"] == "gemini-embedding-001"
    assert _embedding_texts(call["contents"]) == [["a"], ["b"]]
    assert call["config"].output_dimensionality == 256
    assert response.embeddings == [[0.5, 0.6], [0.7]]
    assert response.input_tokens == 6 and response.status == "completed"
    assert client.closed

    no_dimensions_client = _FakeClient(embed_response=_embed_response([[0.9]], prompt_tokens=None))
    _v2_setup(monkeypatch, no_dimensions_client, no_credit_usage=True)
    no_dimensions = _run(embedding_module.embedding_service.embed(
        EmbeddingRequest(provider="gemini", model="gemini-embedding-001", input="hi"),
        _user(),
    ))
    assert no_dimensions_client.embed_calls[0]["config"] is None
    assert no_dimensions.input_tokens == 1


def test_v2_embeddings_record_platform_credit_and_byok_usage(monkeypatch):
    captured = []
    monkeypatch.setattr(embedding_module, "agent_has_fixed_credits", lambda *_a: False)
    monkeypatch.setattr(embedding_module, "resolve_credential_name", lambda *_a, **_k: "My Embedding Key")
    monkeypatch.setattr(
        embedding_module,
        "post_platform_credit_usage",
        lambda provider, entries, _token: captured.append(("platform", provider, entries)),
    )
    monkeypatch.setattr(
        embedding_module,
        "post_byok_usage",
        lambda provider, entries, _token: captured.append(("byok", provider, entries)),
    )
    platform_request = EmbeddingRequest(
        provider="gemini",
        model="gemini-embedding-001",
        input="hi",
        reference_type="KnowledgeBase",
        reference_id="kb-1",
        reference_name="KB",
        action="Ingestion",
    )
    byok_request = EmbeddingRequest(
        provider="gemini",
        model="gemini-embedding-2-preview",
        input="hi",
        credential_name="my-embedding",
        reference_type="KnowledgeBase",
        reference_id="kb-1",
        reference_name="KB",
        action="Search",
    )

    platform_client = _FakeClient(embed_response=_embed_response([[0.1]], prompt_tokens=9))
    _v2_setup(monkeypatch, platform_client, platform=True)
    platform_response = _run(embedding_module.embedding_service.embed(platform_request, _user()))

    byok_client = _FakeClient(embed_response=_embed_response([[0.2]], prompt_tokens=5))
    _v2_setup(monkeypatch, byok_client, credential_name="My Embedding Key")
    byok_response = _run(embedding_module.embedding_service.embed(byok_request, _user()))

    assert platform_response.credential_name is None
    assert byok_response.credential_name == "My Embedding Key"
    assert [(kind, provider) for kind, provider, _entries in captured] == [
        ("platform", "gemini"),
        ("byok", "gemini"),
    ]
    platform_entries = captured[0][2]
    byok_entries = captured[1][2]
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in platform_entries] == [
        ("GeminiEmbeddingV1", 9),
    ]
    assert [(entry["ServiceType"], entry["ConsumedUnit"]) for entry in byok_entries] == [
        ("GeminiEmbeddingV2Preview", 5),
    ]
    assert byok_entries[0]["Provider"] == "gemini"
    assert byok_entries[0]["CredentialName"] == "My Embedding Key"


def test_v2_embedding_failure_is_a_502_without_the_key(monkeypatch):
    client = _FakeClient(error=_api_error(401, f"API key not valid: {KEY}"))
    _v2_setup(monkeypatch, client, no_credit_usage=True)

    with pytest.raises(HTTPException) as error:
        _run(embedding_module.embedding_service.embed(
            EmbeddingRequest(provider="gemini", model="gemini-embedding-001", input="hi"),
            _user(),
        ))

    assert error.value.status_code == 502
    assert "failed to compute embeddings" in error.value.detail
    assert "API key not valid" in error.value.detail
    assert KEY not in error.value.detail


def test_v2_embedding_missing_byok_host_is_rejected_before_any_call(monkeypatch):
    client = _FakeClient(embed_response=_embed_response([[0.1]], prompt_tokens=1))
    built, _ = _v2_setup(monkeypatch, client, api_base=None, no_credit_usage=True)

    with pytest.raises(HTTPException) as error:
        _run(embedding_module.embedding_service.embed(
            EmbeddingRequest(
                provider="gemini",
                model="gemini-embedding-001",
                input="hi",
                credential_name="my-key",
            ),
            _user(),
        ))

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid BYOK credentials"
    assert built == [] and client.embed_calls == []
