"""Provider dispatcher: one decision for both text routes and both embedding routes.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_provider_dispatcher.py -q
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.features.litellm.core.provider_registry import get_credit_service_type
from app.features.llm_providers.llm_providers_factory import get_llm_provider
from app.features.llm_providers.llm_providers_gemini import GeminiProvider
from app.features.llm_providers.llm_providers_openai import OpenAIProvider
from app.features.llm_providers.provider_dispatcher import decide, get_provider_for_request


def test_legacy_gemini_alias_resolves_to_the_canonical_provider():
    assert decide("googlegemini") == "gemini"
    assert decide("gemini") == "gemini"


def test_unknown_provider_is_rejected_on_platform_credentials():
    with pytest.raises(HTTPException) as error:
        decide("not-a-provider")
    assert error.value.status_code == 400


def test_both_gemini_names_reach_the_gemini_adapter():
    assert isinstance(get_llm_provider("googlegemini"), GeminiProvider)
    assert isinstance(get_provider_for_request("gemini"), GeminiProvider)
    assert isinstance(get_provider_for_request("openai", "key"), OpenAIProvider)


def test_gemini_embedding_models_have_platform_credit_services():
    assert get_credit_service_type("googlegemini", "gemini-embedding-001", "service") == "GeminiEmbeddingV1"
    assert get_credit_service_type("gemini", "gemini-embedding-2-preview", "service") == "GeminiEmbeddingV2Preview"


def test_provider_without_a_legacy_adapter_is_rejected_as_bad_request():
    with pytest.raises(HTTPException) as error:
        get_provider_for_request("xai", "key")
    assert error.value.status_code == 400


class _FakeUser:
    access_token = "jwt"
    space_id = "space-1"


def test_embedding_route_serves_a_googlegemini_knowledge_base_on_platform_credentials(monkeypatch):
    import asyncio

    import app.features.litellm.embeddings.embedding_service as embedding_module
    from app.features.litellm.core.schemas import EmbeddingRequest
    from app.features.litellm.embeddings.routes import generate_embeddings_route

    calls = []

    async def fake_embed(req, input_texts, user):
        calls.append((req.provider, req.model, input_texts))
        return [[0.1, 0.2]], 3

    async def litellm_must_not_run(*_a, **_k):
        raise AssertionError("Gemini embeddings must not go through LiteLLM")

    monkeypatch.setattr(embedding_module.gemini_embeddings, "embed", fake_embed)
    monkeypatch.setattr(embedding_module.embedding_service._litellm, "embed", litellm_must_not_run)
    monkeypatch.setattr(embedding_module, "check_sufficient_credits", lambda *_a, **_k: None)
    monkeypatch.setattr(embedding_module.embedding_service, "_post_credit_usage", lambda *_a: None)
    monkeypatch.setattr(embedding_module.embedding_service, "_post_byok_usage", lambda *_a: None)

    request = EmbeddingRequest(provider="googlegemini", model="gemini-embedding-001", input="hi")
    response = asyncio.run(generate_embeddings_route(request, _FakeUser()))

    assert calls == [("gemini", "gemini-embedding-001", ["hi"])]
    assert response.provider == "gemini"
    assert response.embeddings == [[0.1, 0.2]]
    assert response.input_tokens == 3


def test_platform_embedding_of_an_unpriced_model_is_refused(monkeypatch):
    import asyncio

    from app.features.litellm.core.schemas import EmbeddingRequest
    from app.features.litellm.embeddings.embedding_service import embedding_service

    request = EmbeddingRequest(provider="openai", model="text-embedding-3-large", input="hi")
    with pytest.raises(HTTPException) as error:
        asyncio.run(embedding_service.embed(request, _FakeUser()))
    assert error.value.status_code == 400
