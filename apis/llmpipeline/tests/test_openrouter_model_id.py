"""Tenant model lists store LiteLLM IDs that must map to bare OpenRouter IDs."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.features.langgraph.providers.openrouter_provider import (
    create_openrouter_model,
    normalize_openrouter_model_id,
)
from app.features.llm_providers.openrouter.sdk import _model_name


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
    ("model", "expected"),
    [
        ("OpenRouter/openai/gpt-4o", "openai/gpt-4o"),
        ("  openrouter/openai/gpt-4o  ", "openai/gpt-4o"),
        ("openrouter/auto", "openrouter/auto"),
        ("openrouter/free", "openrouter/free"),
        ("openrouter/openrouter/auto", "openrouter/auto"),
    ],
)
def test_sdk_model_name_strips_catalog_prefixes_and_keeps_openrouter_models(model, expected):
    assert _model_name(model) == expected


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
