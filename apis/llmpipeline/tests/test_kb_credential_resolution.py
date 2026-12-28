"""KB credential resolution regression tests.

A knowledge base stores vault credential IDs, but provider calls resolve
credentials by name. Retrieval must map those IDs to names for the current
tenant and environment, and must never reuse a mismatched LLM credential for
embeddings. The SQL and vector store are faked; no provider or database is
required.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from app.features.auth.authenticated_user import User
from app.features.llm_providers import llm_kb_retrieval
from app.features.llm_providers.llm_kb_retrieval import (
    KnowledgeBaseLookupError,
    _resolve_kb_credential,
    _resolve_kb_embedding_configs,
    _resolve_kb_embedding_credential,
    clear_kb_context_cache,
    search_knowledge,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows


class _FakeSession:
    def __init__(self, rows):
        self.rows = rows
        self.executions = []

    async def execute(self, statement, params=None):
        self.executions.append((statement, params))
        return _FakeResult(self.rows)


class _FakeSessionContext:
    def __init__(self, session=None):
        self.session = session or SimpleNamespace(info={})

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *args):
        return None


class _VectorStore:
    def __init__(self, chunk: str = "Leave is 20 days."):
        self.chunk = chunk
        self.queries = []

    async def query_document(self, request, user):
        self.queries.append(request)
        return SimpleNamespace(
            error=None,
            chunks=[
                SimpleNamespace(
                    content=self.chunk,
                    similarity_score=0.9,
                )
            ],
        )


def _kb_row(
    name: str,
    *,
    embedding_credential_name: str | None = None,
    store_credential_name: str | None = None,
) -> dict:
    return {
        "kb_name": name,
        "embedding_provider": "openai",
        "embedding_model": "text-embedding-3-small",
        "embedding_credential_id": (
            "embed-id" if embedding_credential_name else None
        ),
        "embedding_credential_name": embedding_credential_name,
        "store_credential_id": "store-id" if store_credential_name else None,
        "store_credential_name": store_credential_name,
        "vector_store": "pgvector",
        "created_on": None,
        "file_count": 1,
    }


def _request(**overrides) -> LLMRequest:
    fields = {
        "provider": "openai",
        "model": "gpt-4o-mini",
        "input": "return policy",
        "kb_names": ["Leave_Policy"],
        "top_k": 3,
        "source_threshold": 0.2,
        "ref_type": "Agent",
        "ref_id": "33333333-3333-3333-3333-333333333333",
        "ref_name": "Support Agent",
        "action": "AgentExecution",
    }
    fields.update(overrides)
    return LLMRequest(**fields)


def _user() -> User:
    return User(
        user_id=UUID("22222222-2222-2222-2222-222222222222"),
        username="voice-tester",
        roles=[],
        tenant_id=TENANT_ID,
        access_token="worker-token",
        env_type="prod",
    )


def _patch_vector_store(monkeypatch, store: _VectorStore) -> None:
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
    monkeypatch.setattr(
        llm_kb_retrieval,
        "get_vector_store",
        lambda _store, _db: store,
    )


class TestKbCredentialResolution:
    def test_explicit_kb_credential_wins_over_the_request_credential(self):
        request = _request(
            provider="googlegemini",
            credential_name="gemini-key",
        )
        config = {
            "embedding_provider": "openai",
            "embedding_credential_name": "kb-openai-key",
        }

        assert _resolve_kb_embedding_credential(config, request) == "kb-openai-key"

    def test_matching_provider_aliases_reuse_the_request_credential(self):
        request = _request(
            provider="googlegemini",
            credential_name="gemini-key",
        )
        config = {
            "embedding_provider": "gemini",
            "embedding_credential_name": None,
        }

        assert _resolve_kb_embedding_credential(config, request) == "gemini-key"

    def test_mismatched_provider_does_not_reuse_the_request_credential(self):
        request = _request(
            provider="googlegemini",
            credential_name="gemini-key",
        )
        config = {
            "embedding_provider": "openai",
            "embedding_credential_name": None,
        }

        assert _resolve_kb_embedding_credential(config, request) is None

    def test_matching_provider_without_a_request_credential_stays_platform(self):
        request = _request(provider="openai", credential_name=None)
        config = {
            "embedding_provider": "openai",
            "embedding_credential_name": None,
        }

        assert _resolve_kb_embedding_credential(config, request) is None

    def test_store_credential_uses_the_configured_name(self):
        config = {"store_credential_name": "pgvector-key"}

        assert (
            _resolve_kb_credential(config, "store_credential_name", "fallback-key")
            == "pgvector-key"
        )


class TestKbConfigSql:
    def test_resolves_tenant_and_env_scoped_credential_names(self, monkeypatch):
        session = _FakeSession(
            [
                _kb_row(
                    "Leave_Policy",
                    embedding_credential_name="AV_LOCAL_OPENAI",
                    store_credential_name="pgvector-key",
                ),
                _kb_row("Other_KB"),
            ]
        )
        monkeypatch.setattr(
            llm_kb_retrieval,
            "get_db_session_context",
            lambda _name: _FakeSessionContext(session),
        )

        configs = asyncio.run(
            _resolve_kb_embedding_configs(
                [" Leave_Policy ", "Other_KB", "Leave_Policy"],
                tenant_id="tenant-1",
                env_type="Prod",
            )
        )

        assert [config["kb_name"] for config in configs] == [
            "Leave_Policy",
            "Other_KB",
        ]
        assert configs[0]["embedding_credential_name"] == "AV_LOCAL_OPENAI"
        assert configs[0]["store_credential_name"] == "pgvector-key"
        assert configs[1]["embedding_credential_name"] is None
        assert configs[1]["store_credential_name"] is None

        [(statement, params)] = session.executions
        assert params == {
            "tenant_id": "tenant-1",
            "env_type": "prod",
            "kb_names": ["Leave_Policy", "Other_KB"],
        }

        sql = str(statement)
        assert 'kb."IsDisabled" = false' in sql
        assert 'embed_cred."Name"::text AS embedding_credential_name' in sql
        assert 'store_cred."Name"::text AS store_credential_name' in sql
        for alias, id_column in (
            ("embed_cred", "EmbeddingCredentialId"),
            ("store_cred", "StoreCredentialId"),
        ):
            assert f'LEFT JOIN "vault_Credentials" AS {alias}' in sql
            assert f'{alias}."Id" = kb."{id_column}"' in sql
            assert f'{alias}."TenantId" = kb."TenantId"' in sql
            assert f'{alias}."IsDisabled" = false' in sql
            assert f'lower({alias}."Scope"::text) = \'tenant\'' in sql
            assert f'lower({alias}."EnvType"::text) = :env_type' in sql


class TestKbConfigMissing:
    def test_missing_kb_error_names_the_missing_kb_and_env(self, monkeypatch):
        warning = MagicMock()
        monkeypatch.setattr(llm_kb_retrieval.logger, "warning", warning)
        session = _FakeSession([])
        monkeypatch.setattr(
            llm_kb_retrieval,
            "get_db_session_context",
            lambda _name: _FakeSessionContext(session),
        )

        with pytest.raises(KnowledgeBaseLookupError):
            asyncio.run(
                _resolve_kb_embedding_configs(
                    ["Leave_Policy"], tenant_id="tenant-1", env_type="Prod"
                )
            )

        rendered = "\n".join(
            call.args[0] % call.args[1:] for call in warning.call_args_list
        )
        assert "[KB-RETRIEVAL] Knowledge base lookup failed" in rendered
        assert "Leave_Policy" in rendered
        assert "prod" in rendered


class TestSearchKnowledgeCredentials:
    def setup_method(self):
        clear_kb_context_cache()

    def teardown_method(self):
        clear_kb_context_cache()

    def _patch_configs(self, monkeypatch, *, embedding_credential_name=None):
        async def configs(**_kwargs):
            return [
                {
                    "kb_name": "Leave_Policy",
                    "embedding_provider": "openai",
                    "embedding_model": "text-embedding-3-small",
                    "embedding_credential_id": None,
                    "embedding_credential_name": embedding_credential_name,
                    "store_credential_id": None,
                    "store_credential_name": None,
                    "vector_store": "pgvector",
                }
            ]

        monkeypatch.setattr(
            llm_kb_retrieval,
            "_resolve_kb_embedding_configs",
            configs,
        )

    def test_gemini_llm_with_openai_kb_uses_platform_embeddings(self, monkeypatch):
        store = _VectorStore()
        self._patch_configs(monkeypatch)
        _patch_vector_store(monkeypatch, store)
        request = _request(
            provider="googlegemini",
            credential_name="gemini-key",
        )

        context = asyncio.run(
            search_knowledge("leave policy", request, _user())
        )

        assert "Leave is 20 days." in context
        [query] = store.queries
        assert query.embedding_provider == "openai"
        assert query.embedding_credential_name is None

    def test_matching_llm_provider_passes_its_credential_to_embeddings(
        self,
        monkeypatch,
    ):
        store = _VectorStore()
        self._patch_configs(monkeypatch)
        _patch_vector_store(monkeypatch, store)
        request = _request(
            provider="openai",
            credential_name="AV_LOCAL_OPENAI",
        )

        asyncio.run(search_knowledge("leave policy", request, _user()))

        [query] = store.queries
        assert query.embedding_credential_name == "AV_LOCAL_OPENAI"

    def test_kb_embedding_credential_name_is_forwarded(self, monkeypatch):
        store = _VectorStore()
        self._patch_configs(
            monkeypatch,
            embedding_credential_name="kb-openai-key",
        )
        _patch_vector_store(monkeypatch, store)
        request = _request(
            provider="googlegemini",
            credential_name="gemini-key",
        )

        asyncio.run(search_knowledge("leave policy", request, _user()))

        [query] = store.queries
        assert query.embedding_credential_name == "kb-openai-key"
