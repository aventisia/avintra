"""BYOK usage booking: an unmapped model must use service types the backend knows.

The Accounts API binds ``ServiceType`` to its enum, so a generated per-model name
that the enum lacks fails the whole bulk request. Platform credits keep their
existing generated fallback.

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_byok_usage_service_types.py -q
"""

from __future__ import annotations

import pytest

from app.features.langgraph.services import credit_usage_service as module
from app.features.langgraph.services.credit_usage_service import (
    ANTHROPIC_FALLBACK_MAP,
    CreditUsageService,
    _resolve_byok_service_map,
    _resolve_service_map,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest, LLMResponse


def _request(model: str, provider: str = "openai") -> LLMRequest:
    return LLMRequest(
        provider=provider,
        model=model,
        input="hi",
        ref_type="Agent",
        ref_id="agent-1",
        ref_name="Support Agent",
        action="AgentExecution",
        credential_name="vault-openai",
    )


def _response(model: str, provider: str = "openai") -> LLMResponse:
    return LLMResponse(
        provider=provider,
        model=model,
        output="hello",
        input_tokens=120,
        input_cached_tokens=20,
        output_tokens=40,
    )


@pytest.fixture
def posted(monkeypatch) -> list[tuple[str, list[dict], str]]:
    calls: list[tuple[str, list[dict], str]] = []
    monkeypatch.setattr(
        module,
        "post_byok_usage",
        lambda provider, entries, jwt: calls.append((provider, entries, jwt)),
    )
    monkeypatch.setattr(
        module, "resolve_credential_name", lambda name, jwt=None, **_kwargs: "Vault OpenAI"
    )
    return calls


def test_unmapped_openai_model_books_byok_usage_to_the_custom_service_types(posted):
    CreditUsageService().post_byok_usage(
        _request("gpt-6-luna"), _response("gpt-6-luna"), "jwt", "space-1"
    )

    assert len(posted) == 1
    _, entries, _ = posted[0]
    assert {entry["ServiceType"] for entry in entries} == {
        ANTHROPIC_FALLBACK_MAP.input,
        ANTHROPIC_FALLBACK_MAP.output,
        ANTHROPIC_FALLBACK_MAP.cache,
    }
    assert {entry["Model"] for entry in entries} == {"gpt-6-luna"}


def test_mapped_openai_model_keeps_its_own_service_types(posted):
    CreditUsageService().post_byok_usage(
        _request("gpt-4o-mini"), _response("gpt-4o-mini"), "jwt", "space-1"
    )

    _, entries, _ = posted[0]
    assert {entry["ServiceType"] for entry in entries} == {
        "Gpt4oMiniInput",
        "Gpt4oMiniOutput",
        "Gpt4oMiniCached",
    }


def test_prefixed_mapped_model_resolves_through_the_normalized_name(posted):
    CreditUsageService().post_byok_usage(
        _request("openai/gpt-4o-mini"), _response("gpt-4o-mini"), "jwt", None
    )

    _, entries, _ = posted[0]
    assert {entry["ServiceType"] for entry in entries} == {
        "Gpt4oMiniInput",
        "Gpt4oMiniOutput",
        "Gpt4oMiniCached",
    }


def test_unmapped_model_on_an_unmapped_provider_uses_the_custom_service_types():
    service_map = _resolve_byok_service_map("mistral", "mistral-large")

    assert service_map is ANTHROPIC_FALLBACK_MAP


def test_platform_credits_keep_the_generated_fallback_names():
    service_map = _resolve_service_map("openai", "gpt-6-luna")

    assert service_map.input == "Gpt6LunaInput"
    assert service_map.output == "Gpt6LunaOutput"
    assert service_map.cache == "Gpt6LunaCached"
