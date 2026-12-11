"""The configured reasoning effort reaches every OpenAI reasoning family, including gpt-6."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from langchain_core.messages import HumanMessage

from app.features.langgraph.providers.openai_provider import (
    _supports_reasoning_effort,
    create_openai_model,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest

USER = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None)


@pytest.mark.parametrize(
    "model",
    ["o3-mini", "gpt-5", "gpt-5.5", "gpt-6-luna", "GPT-6.1-sol", "openai/gpt-6-astra"],
)
def test_reasoning_families_accept_effort(model):
    assert _supports_reasoning_effort(model) is True


@pytest.mark.parametrize("model", ["gpt-4o-mini", "gpt-4.1", "gpt-5-chat-latest", "gpt-6-chat-latest", ""])
def test_other_models_never_receive_effort(model):
    assert _supports_reasoning_effort(model) is False


def _payload(model: str, effort: str | None) -> dict:
    request = LLMRequest(
        provider="openai",
        model=model,
        input="hi",
        conversation_id="c1",
        action="AgentExecution",
        credential_name="cred",
        reasoning_effort=effort,
    )
    credential = {"data": {"ApiKey": "sk-test", "Url": "https://api.openai.com/v1"}}
    with patch(
        "app.features.langgraph.providers.openai_provider.VaultCredentialManager"
    ) as manager:
        manager.return_value.get_vault_credential_secret_by_name.return_value = credential
        chat_model = create_openai_model(request, USER)
    return chat_model._get_request_payload([HumanMessage("hi")])


def test_gpt6_effort_is_sent_to_the_provider():
    assert _payload("gpt-6-luna", "low")["extra_body"] == {"reasoning_effort": "low"}


def test_effort_is_not_sent_to_a_non_reasoning_model():
    assert "reasoning_effort" not in (_payload("gpt-4o-mini", "low").get("extra_body") or {})
