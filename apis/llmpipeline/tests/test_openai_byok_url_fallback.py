"""OpenAI BYOK credentials without a URL fall back to the configured API URL.

A vault credential such as ``AV_LOCAL_OPENAI`` stores the API key without an
explicit base URL. The provider must keep its configured default URL instead
of overwriting it with ``None`` and failing on ``NoneType.rstrip``.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.features.auth.authenticated_user import User
from app.features.llm_providers import llm_providers_openai
from app.features.llm_providers.llm_providers_schemas import (
    EmbeddingRequest,
    LLMRequest,
)


class _Response:
    ok = True
    is_success = True
    status_code = 200
    text = ""

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class _AsyncClient:
    def __init__(self, payload):
        self._payload = payload
        self.posts = []

    async def post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        return _Response(self._payload)


class _FakeHttpxAsyncClient:
    posts = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, **kwargs):
        type(self).posts.append((url, kwargs))
        raise RuntimeError("stop after URL capture")


class _FakeStreamResponse:
    def raise_for_status(self):
        return None

    async def aiter_lines(self):
        if False:
            yield ""


class _FakeStreamContext:
    async def __aenter__(self):
        return _FakeStreamResponse()

    async def __aexit__(self, *args):
        return None


class _FakeStreamingClient(_FakeHttpxAsyncClient):
    streams = []

    def stream(self, method, url, **kwargs):
        type(self).streams.append((method, url, kwargs))
        return _FakeStreamContext()


class _Credits:
    def has_sufficient_credits(self, task, jwt):
        return True

    def post_credit_usage(self, task, request, jwt):
        return True


def _user() -> User:
    return User(
        user_id=uuid4(),
        username="user",
        roles=[],
        tenant_id=uuid4(),
        access_token="token",
    )


def _patch_byok(monkeypatch, data: dict) -> None:
    monkeypatch.setattr(llm_providers_openai, "is_byok", lambda _name: True)
    monkeypatch.setattr(
        llm_providers_openai.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda self, **_: {"data": data},
    )


def test_byok_embeddings_fall_back_to_the_default_api_url(monkeypatch):
    client = _AsyncClient(
        {
            "data": [{"embedding": [0.25, 0.5]}],
            "usage": {"total_tokens": 3},
        }
    )
    monkeypatch.setattr(
        llm_providers_openai,
        "async_httpx_client",
        lambda: client,
    )
    _patch_byok(monkeypatch, {"ApiKey": "byok-key"})
    monkeypatch.setattr(
        llm_providers_openai.OpenAIProvider,
        "_build_embedding_byok_usage",
        lambda self, *_: None,
    )
    request = EmbeddingRequest(
        provider="openai",
        model="text-embedding-3-small",
        input="hello",
        action="AgentExecution",
        credential_name="AV_LOCAL_OPENAI",
    )
    provider = llm_providers_openai.OpenAIProvider(
        api_url="https://default.test/v1",
        api_key="platform-key",
    )

    response = asyncio.run(provider.generate_embeddings(request, _user()))

    assert response.status == "completed"
    assert response.embeddings == [[0.25, 0.5]]
    [(url, kwargs)] = client.posts
    assert url == "https://default.test/v1/embeddings"
    assert kwargs["headers"]["Authorization"] == "Bearer byok-key"


def test_platform_embeddings_without_a_credential_use_the_provider_key(
    monkeypatch,
):
    client = _AsyncClient(
        {
            "data": [{"embedding": [0.5]}],
            "usage": {"total_tokens": 2},
        }
    )
    monkeypatch.setattr(
        llm_providers_openai,
        "async_httpx_client",
        lambda: client,
    )
    monkeypatch.setattr(llm_providers_openai, "is_byok", lambda _name: False)
    monkeypatch.setattr(
        llm_providers_openai,
        "CreditManagerService",
        _Credits,
    )
    request = EmbeddingRequest(
        provider="openai",
        model="text-embedding-3-small",
        input="hello",
        action="AgentExecution",
        credential_name=None,
    )
    provider = llm_providers_openai.OpenAIProvider(
        api_url="https://platform.test/v1",
        api_key="platform-key",
    )

    response = asyncio.run(provider.generate_embeddings(request, _user()))

    assert response.status == "completed"
    assert response.embeddings == [[0.5]]
    [(url, kwargs)] = client.posts
    assert url == "https://platform.test/v1/embeddings"
    assert kwargs["headers"]["Authorization"] == "Bearer platform-key"


@pytest.mark.parametrize(
    "data",
    [{"ApiKey": ""}, {"Url": "https://custom.test/v1"}, {}],
)
def test_byok_credentials_without_an_api_key_fail_fast(monkeypatch, data):
    _patch_byok(monkeypatch, data)
    request = EmbeddingRequest(
        provider="openai",
        model="text-embedding-3-small",
        input="hello",
        action="AgentExecution",
        credential_name="AV_LOCAL_OPENAI",
    )
    provider = llm_providers_openai.OpenAIProvider(
        api_url="https://default.test/v1",
        api_key="platform-key",
    )

    with pytest.raises(HTTPException) as raised:
        asyncio.run(provider.generate_embeddings(request, _user()))

    assert raised.value.status_code == 400


def test_byok_non_streaming_llm_falls_back_to_the_default_api_url(monkeypatch):
    _FakeHttpxAsyncClient.posts = []
    monkeypatch.setattr(
        llm_providers_openai.httpx,
        "AsyncClient",
        _FakeHttpxAsyncClient,
    )
    _patch_byok(monkeypatch, {"ApiKey": "byok-key"})
    request = LLMRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="hello",
        action="AgentExecution",
        credential_name="AV_LOCAL_OPENAI",
    )
    provider = llm_providers_openai.OpenAIProvider(
        api_url="https://default.test/v1",
        api_key="platform-key",
    )

    response = asyncio.run(provider.generate_llm_response(request, _user()))

    assert response.status == "failed"
    [(url, kwargs)] = _FakeHttpxAsyncClient.posts
    assert url == "https://default.test/v1/responses"
    assert kwargs["headers"]["Authorization"] == "Bearer byok-key"


def test_byok_streaming_llm_falls_back_to_the_default_api_url(monkeypatch):
    _FakeStreamingClient.streams = []
    monkeypatch.setattr(
        llm_providers_openai.httpx,
        "AsyncClient",
        _FakeStreamingClient,
    )
    _patch_byok(monkeypatch, {"ApiKey": "byok-key"})
    request = LLMRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="hello",
        action="AgentExecution",
        credential_name="AV_LOCAL_OPENAI",
    )
    provider = llm_providers_openai.OpenAIProvider(
        api_url="https://default.test/v1",
        api_key="platform-key",
    )

    async def collect():
        return [
            chunk
            async for chunk in provider.stream_llm_response(
                request,
                "job-1",
                _user(),
            )
        ]

    chunks = asyncio.run(collect())

    assert chunks == []
    [(method, url, kwargs)] = _FakeStreamingClient.streams
    assert method == "POST"
    assert url == "https://default.test/v1/responses"
    assert kwargs["headers"]["Authorization"] == "Bearer byok-key"
