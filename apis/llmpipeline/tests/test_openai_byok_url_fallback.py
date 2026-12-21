"""OpenAI BYOK credentials without a URL fall back to the configured API URL.

A vault credential such as ``AV_LOCAL_OPENAI`` stores the API key without an
explicit base URL. The provider must keep its configured default URL instead
of passing ``None`` to the OpenAI client and failing.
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


class _Dumpable:
    def __init__(self, payload):
        self._payload = payload

    def model_dump(self, **_kwargs):
        return self._payload


class _Embeddings:
    def __init__(self, payload):
        self._payload = payload
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return _Dumpable(self._payload)


class _EmptyStream:
    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration

    async def close(self):
        return None


class _Responses:
    def __init__(self, *, error=None):
        self.calls = []
        self._error = error

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return _EmptyStream()


class _FakeClient:
    def __init__(self, *, embeddings_payload=None, responses_error=None):
        self.embeddings = _Embeddings(embeddings_payload)
        self.responses = _Responses(error=responses_error)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None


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


def _patch_build_client(monkeypatch, client):
    calls = []

    def fake_build_client(api_key, base_url, timeout):
        calls.append((api_key, base_url, timeout))
        return client

    monkeypatch.setattr(llm_providers_openai, "build_client", fake_build_client)
    return calls


def _patch_byok(monkeypatch, data: dict) -> None:
    monkeypatch.setattr(llm_providers_openai, "is_byok", lambda _name: True)
    monkeypatch.setattr(
        llm_providers_openai.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda self, **_: {"data": data},
    )


def test_byok_embeddings_fall_back_to_the_default_api_url(monkeypatch):
    client = _FakeClient(
        embeddings_payload={
            "data": [{"embedding": [0.25, 0.5]}],
            "usage": {"total_tokens": 3},
        }
    )
    calls = _patch_build_client(monkeypatch, client)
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
    assert calls == [
        (
            "byok-key",
            "https://default.test/v1",
            llm_providers_openai.EMBEDDING_TIMEOUT_SECONDS,
        )
    ]
    assert client.embeddings.calls[0]["model"] == "text-embedding-3-small"
    assert client.embeddings.calls[0]["input"] == "hello"


def test_platform_embeddings_without_a_credential_use_the_provider_key(
    monkeypatch,
):
    client = _FakeClient(
        embeddings_payload={
            "data": [{"embedding": [0.5]}],
            "usage": {"total_tokens": 2},
        }
    )
    calls = _patch_build_client(monkeypatch, client)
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
    assert calls == [
        (
            "platform-key",
            "https://platform.test/v1",
            llm_providers_openai.EMBEDDING_TIMEOUT_SECONDS,
        )
    ]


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
    client = _FakeClient(responses_error=RuntimeError("stop after client capture"))
    calls = _patch_build_client(monkeypatch, client)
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
    assert calls == [
        (
            "byok-key",
            "https://default.test/v1",
            llm_providers_openai.GENERATION_TIMEOUT_SECONDS,
        )
    ]
    assert len(client.responses.calls) == 1
    assert "stream" not in client.responses.calls[0]


def test_byok_streaming_llm_falls_back_to_the_default_api_url(monkeypatch):
    client = _FakeClient()
    calls = _patch_build_client(monkeypatch, client)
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
    assert calls == [
        (
            "byok-key",
            "https://default.test/v1",
            llm_providers_openai.GENERATION_TIMEOUT_SECONDS,
        )
    ]
    assert len(client.responses.calls) == 1
    assert client.responses.calls[0]["stream"] is True
