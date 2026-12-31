"""Tenant model lists store LiteLLM IDs that must map to bare OpenRouter IDs."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.features.langgraph.providers.openrouter_provider import create_openrouter_model
from app.features.litellm.core.provider_registry import (
    get_credit_service_type,
    normalize_openrouter_model_id,
    validate_model,
)


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("openrouter/deepseek/deepseek-v4-pro", "deepseek/deepseek-v4-pro"),
        ("openrouter/anthropic/claude-4.5-sonnet", "anthropic/claude-4.5-sonnet"),
        ("openrouter/openai/gpt-4o", "openai/gpt-4o"),
        ("openrouter/openrouter/auto", "openrouter/auto"),
        ("openrouter/auto", "openrouter/auto"),
        ("openrouter/free", "openrouter/free"),
        ("OpenRouter/openai/gpt-4o", "openai/gpt-4o"),
        ("OpenRouter/auto", "OpenRouter/auto"),
        ("my-credential/openai/gpt-4o", "my-credential/openai/gpt-4o"),
        ("openai/gpt-4o", "openai/gpt-4o"),
        ("  openrouter/openai/gpt-4o  ", "openai/gpt-4o"),
    ],
)
def test_normalizes_catalog_ids_to_bare_openrouter_ids(model, expected):
    assert normalize_openrouter_model_id(model) == expected


@pytest.mark.parametrize(
    ("model", "kind", "service"),
    [
        ("openrouter/openai/gpt-4o", "input", "Gpt4oInput"),
        ("openrouter/openai/text-embedding-3-small", "service", "OpenRouterOpenAIEmbedding3Small"),
    ],
)
def test_platform_credit_routes_accept_and_bill_catalog_ids(model, kind, service):
    validate_model("openrouter", model)

    assert get_credit_service_type("openrouter", model, kind) == service


def test_create_openrouter_model_strips_the_catalog_provider_prefix():
    llm_request = SimpleNamespace(
        credential_name="cred",
        model="openrouter/deepseek/deepseek-v4-pro",
        max_output_tokens=256,
        is_voice_agent=False,
        action="",
        reasoning_effort=None,
    )
    user = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None)
    credential = {"data": {"ApiKey": "or-test", "Url": "https://openrouter.ai/api/v1"}}

    with patch(
        "app.features.langgraph.providers.openrouter_provider.VaultCredentialManager"
    ) as manager:
        manager.return_value.get_vault_credential_secret_by_name.return_value = credential
        model = create_openrouter_model(llm_request, user)

    assert model.model_name == "deepseek/deepseek-v4-pro"
