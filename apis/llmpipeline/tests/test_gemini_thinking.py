"""Voice turns on Gemini 3+ think at the voice effort, so reply text starts streaming sooner."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.features.langgraph.providers.gemini_provider import (
    create_gemini_model,
    gemini_thinking_kwargs,
)


@pytest.mark.parametrize(
    ("model", "effort", "expected"),
    [
        ("gemini-3.8-flash", "low", {"thinking_level": "low"}),
        ("gemini-3.1-flash-lite", "high", {"thinking_level": "high"}),
        ("models/Gemini-4-pro", "low", {"thinking_level": "low"}),
        ("gemini-2.5-flash", "low", {}),
        ("gemini-3.8-flash", "medium", {}),
        ("gemini-3.8-flash", None, {}),
        ("", "low", {}),
    ],
)
def test_gemini_thinking_kwargs(model, effort, expected):
    assert gemini_thinking_kwargs(model, effort) == expected


def _model(model: str, *, is_voice_agent: bool):
    llm_request = SimpleNamespace(
        credential_name="cred",
        model=model,
        temperature=1.0,
        top_p=1.0,
        max_output_tokens=None,
        reasoning_effort="low",
        is_voice_agent=is_voice_agent,
    )
    user = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None)
    credential = {"data": {"ApiKey": "key", "Url": "https://generativelanguage.googleapis.com"}}
    with patch(
        "app.features.langgraph.providers.gemini_provider.VaultCredentialManager"
    ) as manager:
        manager.return_value.get_vault_credential_secret_by_name.return_value = credential
        return create_gemini_model(llm_request, user)


def test_voice_turn_sends_its_thinking_level():
    assert _model("gemini-3.8-flash", is_voice_agent=True).thinking_level == "low"


def test_non_voice_turn_keeps_the_model_default():
    assert _model("gemini-3.8-flash", is_voice_agent=False).thinking_level is None


def test_openrouter_voice_turn_sends_its_effort():
    from app.features.langgraph.providers.openrouter_provider import create_openrouter_model

    def build(is_voice_agent: bool):
        llm_request = SimpleNamespace(
            credential_name="cred",
            model="google/gemini-3.8-flash",
            temperature=1.0,
            top_p=1.0,
            max_output_tokens=None,
            reasoning_effort="low",
            is_voice_agent=is_voice_agent,
        )
        user = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None)
        credential = {"data": {"ApiKey": "key", "Url": "https://openrouter.ai/api/v1"}}
        with patch(
            "app.features.langgraph.providers.openrouter_provider.VaultCredentialManager"
        ) as manager:
            manager.return_value.get_vault_credential_secret_by_name.return_value = credential
            return create_openrouter_model(llm_request, user)

    assert build(True).reasoning == {"effort": "low"}
    assert build(False).reasoning is None
