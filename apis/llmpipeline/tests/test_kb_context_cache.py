"""Knowledge-base context cache and the retrieval/injection split.

The vector store and the KB configuration query are faked, so no provider or
database is required. Each test starts from an empty cache; the TTL test drives
the clock instead of sleeping.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_kb_context_cache.py -q
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.litellm.core.schemas import LLMGenerationRequest
from app.features.litellm.text_generation.kb_integration import augment_with_kb_context
from app.features.llm_providers import llm_kb_retrieval, llm_providers_routes
from app.features.llm_providers.llm_kb_retrieval import (
    _ContextCache,
    clear_kb_context_cache,
    retrieve_and_inject_kb_context,
    search_knowledge,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
OTHER_TENANT_ID = UUID("99999999-9999-9999-9999-999999999999")


def _user(tenant_id: UUID = TENANT_ID) -> User:
    return User(
        user_id=UUID("22222222-2222-2222-2222-222222222222"),
        username="voice-tester",
        roles=[],
        tenant_id=tenant_id,
        access_token="token",
        env_type="dev",
    )


def _request() -> LLMRequest:
    return LLMRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="return policy",
        kb_names=["kb-one"],
        top_k=3,
        source_threshold=0.2,
        ref_type="Agent",
        ref_id="33333333-3333-3333-3333-333333333333",
        ref_name="Support Agent",
        action="AgentExecution",
    )


class _VectorStore:
    def __init__(self, chunk: str) -> None:
        self._chunk = chunk
        self.queries: list[object] = []

    async def query_document(self, request, user):
        self.queries.append(request)
        return SimpleNamespace(
            error=None,
            chunks=[SimpleNamespace(content=self._chunk, similarity_score=0.9)],
        )


class _FakeSessionContext:
    async def __aenter__(self):
        return SimpleNamespace(info={})

    async def __aexit__(self, *args) -> None:
        return None


def _patch_kb(monkeypatch, store: _VectorStore) -> None:
    async def configs(**_kwargs):
        return [
            {
                "kb_name": "kb-one",
                "embedding_provider": "openai",
                "embedding_model": "text-embedding-3-small",
                "embedding_credential_id": None,
                "store_credential_id": None,
                "vector_store": "pgvector",
            }
        ]

    monkeypatch.setattr(llm_kb_retrieval, "_resolve_kb_embedding_configs", configs)
    monkeypatch.setattr(
        llm_kb_retrieval,
        "get_db_session_context",
        lambda _name: _FakeSessionContext(),
    )
    monkeypatch.setattr(
        llm_kb_retrieval,
        "TenantDB",
        lambda *, session, tenant_id: SimpleNamespace(
            session=session,
            tenant_id=tenant_id,
        ),
    )
    monkeypatch.setattr(llm_kb_retrieval, "get_vector_store", lambda _store, _db: store)


@pytest.fixture(autouse=True)
def _empty_cache():
    clear_kb_context_cache()
    yield
    clear_kb_context_cache()


def test_a_repeated_query_skips_the_vector_store(monkeypatch):
    store = _VectorStore("Refunds are accepted within 30 days.")
    _patch_kb(monkeypatch, store)

    first = asyncio.run(
        search_knowledge("Return  Policy", _request(), _user())
    )
    second = asyncio.run(search_knowledge("return policy", _request(), _user()))

    assert first == second
    assert "Refunds are accepted within 30 days." in first
    assert len(store.queries) == 1


def test_another_tenant_does_not_reuse_the_entry(monkeypatch):
    store = _VectorStore("Refunds are accepted within 30 days.")
    _patch_kb(monkeypatch, store)

    asyncio.run(search_knowledge("return policy", _request(), _user()))
    asyncio.run(search_knowledge("return policy", _request(), _user(OTHER_TENANT_ID)))

    assert len(store.queries) == 2


def test_the_entry_expires_after_the_ttl(monkeypatch):
    store = _VectorStore("Refunds are accepted within 30 days.")
    _patch_kb(monkeypatch, store)
    now = [1000.0]
    monkeypatch.setattr(llm_kb_retrieval, "monotonic", lambda: now[0])

    asyncio.run(search_knowledge("return policy", _request(), _user()))
    now[0] += settings.KB_CONTEXT_CACHE_TTL_SECONDS + 1
    asyncio.run(search_knowledge("return policy", _request(), _user()))

    assert len(store.queries) == 2


def test_a_zero_ttl_disables_the_cache(monkeypatch):
    monkeypatch.setattr(settings, "KB_CONTEXT_CACHE_TTL_SECONDS", 0)
    cache = _ContextCache()
    cache.put(("key",), "context")

    assert cache.get(("key",)) is None


def test_injection_uses_the_cached_context(monkeypatch):
    store = _VectorStore("Refunds are accepted within 30 days.")
    _patch_kb(monkeypatch, store)
    asyncio.run(search_knowledge("return policy", _request(), _user()))

    request = _request()
    asyncio.run(retrieve_and_inject_kb_context(request, _user()))

    assert request.input.startswith("[Knowledge Base Context]")
    assert request.input.endswith("return policy")
    assert len(store.queries) == 1


def test_a_lookup_failure_injects_a_failed_context_note(monkeypatch):
    async def fail(**_kwargs):
        raise RuntimeError("vector store down")

    monkeypatch.setattr(llm_kb_retrieval, "_resolve_kb_embedding_configs", fail)
    request = _request()

    asyncio.run(retrieve_and_inject_kb_context(request, _user()))

    assert request.input.startswith("[Knowledge Base Context]")
    assert "Knowledge base lookup failed" in request.input
    assert request.input.endswith("return policy")


@pytest.mark.parametrize("is_chat_agent", [True, False])
def test_only_a_chat_agent_generate_request_gets_the_failure_note(
    monkeypatch, is_chat_agent
):
    async def fail(**_kwargs):
        raise RuntimeError("vector store down")

    monkeypatch.setattr(llm_kb_retrieval, "_resolve_kb_embedding_configs", fail)
    request = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="return policy",
        kb_names=["kb-one"],
        is_chat_agent=is_chat_agent,
    )

    asyncio.run(augment_with_kb_context(request, _user()))

    assert ("Knowledge base lookup failed" in request.input) is is_chat_agent
    assert request.input.endswith("return policy")


@pytest.mark.parametrize("is_chat_agent", [True, False])
def test_only_a_chat_agent_legacy_generate_gets_the_failure_note(
    monkeypatch, is_chat_agent
):
    async def fail(**_kwargs):
        raise RuntimeError("vector store down")

    class _Provider:
        async def generate_llm_response(self, llm_request, user):
            return llm_request.input

    monkeypatch.setattr(llm_kb_retrieval, "_resolve_kb_embedding_configs", fail)
    monkeypatch.setattr(
        llm_providers_routes, "get_provider_for_request", lambda *_args: _Provider()
    )
    request = _request()
    request.is_chat_agent = is_chat_agent

    sent = asyncio.run(
        llm_providers_routes.generate_llm_response_route(request, _user())
    )

    assert ("Knowledge base lookup failed" in sent) is is_chat_agent
    assert sent.endswith("return policy")
