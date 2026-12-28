"""Tenant model lists store LiteLLM IDs that must map to bare Gemini API IDs."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.features.langgraph.providers.gemini_provider import (
    create_gemini_model,
    normalize_gemini_model_id,
)


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("gemini/gemini-3.8-flash", "gemini-3.8-flash"),
        ("google/gemini-3.8-flash", "gemini-3.8-flash"),
        ("google_gemini/gemini-3.8-flash", "gemini-3.8-flash"),
        ("googlegemini/gemini-3.8-flash", "gemini-3.8-flash"),
        ("googleai/gemini-3.8-flash", "gemini-3.8-flash"),
        ("my-credential/gemini-3.8-flash", "my-credential/gemini-3.8-flash"),
        ("gemini-3.8-flash", "gemini-3.8-flash"),
        ("  gemini/gemini-3.8-flash  ", "gemini-3.8-flash"),
    ],
)
def test_normalizes_catalog_ids_to_bare_gemini_ids(model, expected):
    assert normalize_gemini_model_id(model) == expected


def test_create_gemini_model_strips_the_catalog_provider_prefix():
    llm_request = SimpleNamespace(
        credential_name="cred",
        model="gemini/gemini-3.8-flash",
        max_output_tokens=256,
        is_voice_agent=False,
    )
    user = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None)
    credential = {"data": {"ApiKey": "gm-test", "Url": "https://generativelanguage.googleapis.com/v1beta"}}

    with patch(
        "app.features.langgraph.providers.gemini_provider.VaultCredentialManager"
    ) as manager:
        manager.return_value.get_vault_credential_secret_by_name.return_value = credential
        model = create_gemini_model(llm_request, user)

    assert model.model == "gemini-3.8-flash"
    assert model.base_url == "https://generativelanguage.googleapis.com"
