"""Home chat and voice turns send the provider's thinking setting for Gemini and OpenRouter."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.features.langgraph.providers.gemini_provider import (
    create_gemini_model,
    gemini_thinking_kwargs,
)
from app.features.langgraph.providers.openrouter_provider import create_openrouter_model


@pytest.mark.parametrize(
    ("model", "effort", "expected"),
    [
        ("gemini-3.8-flash", "low", {"thinking_level": "low"}),
        ("gemini-3.1-flash-lite", "high", {"thinking_level": "high"}),
        ("models/Gemini-4-pro", "low", {"thinking_level": "low"}),
        ("gemini-3.8-flash", "medium", {"thinking_level": "medium"}),
        ("gemini-2.5-flash", "low", {"thinking_budget": 1024}),
        ("gemini-2.5-pro", "medium", {"thinking_budget": 8192}),
        ("gemini-2.5-flash-lite", "high", {"thinking_budget": 24576}),
        ("gemini-2.5-flash", None, {}),
        ("gemini-2.0-flash", "low", {}),
        ("gemini-3.8-flash", "xhigh", {}),
        ("gemini-3.8-flash", None, {}),
        ("", "low", {}),
    ],
)
def test_gemini_thinking_kwargs(model, effort, expected):
    assert gemini_thinking_kwargs(model, effort) == expected


def _model(
    model: str,
    *,
    effort: str = "low",
    action: str = "LandingChat",
    is_voice_agent: bool = False,
):
    llm_request = SimpleNamespace(
        credential_name="cred",
        model=model,
        max_output_tokens=None,
        reasoning_effort=effort,
        action=action,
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
    chat_model = _model("gemini-3.8-flash", is_voice_agent=True)
    assert chat_model.thinking_level == "low"
    assert chat_model.temperature is None


def test_home_chat_turn_sends_its_thinking_level():
    chat_model = _model("gemini-3.8-flash")
    assert chat_model.thinking_level == "low"
    assert chat_model.temperature is None


def test_home_chat_turn_sends_a_thinking_budget_for_gemini_2_5():
    chat_model = _model("gemini-2.5-flash")
    assert chat_model.thinking_budget == 1024
    assert chat_model.thinking_level is None


def test_agent_turn_keeps_the_model_default():
    assert _model("gemini-3.8-flash", action="AgentExecution").thinking_level is None


@pytest.mark.parametrize(
    ("effort", "level"),
    [("low", "LOW"), ("medium", "MEDIUM"), ("high", "HIGH")],
)
def test_gemini_3_thinking_level_builds_a_valid_request(effort, level):
    from langchain_core.messages import HumanMessage

    chat_model = _model("gemini-3.8-flash", effort=effort)
    request = chat_model._prepare_request([HumanMessage("hi")])

    assert request["config"].thinking_config.thinking_level.value == level


def test_gemini_2_5_thinking_budget_builds_a_valid_request():
    from langchain_core.messages import HumanMessage

    chat_model = _model("gemini-2.5-flash")
    request = chat_model._prepare_request([HumanMessage("hi")])

    assert request["config"].thinking_config.thinking_budget == 1024


def test_gemini_3_google_search_and_thinking_level_build_a_valid_request():
    from langchain_core.messages import HumanMessage

    from app.features.langgraph.providers.web_search import web_search_tool

    chat_model = _model("gemini-3.8-flash")
    bound = chat_model.bind_tools([web_search_tool("googlegemini")])
    request = chat_model._prepare_request([HumanMessage("hi")], **bound.kwargs)

    assert request["config"].thinking_config.thinking_level.value == "LOW"
    assert request["config"].tools[0].google_search is not None


def _openrouter(model: str, *, effort: str | None = "low", action: str = "LandingChat", is_voice_agent: bool = False):
    llm_request = SimpleNamespace(
        credential_name="cred",
        model=model,
        max_output_tokens=None,
        reasoning_effort=effort,
        action=action,
        is_voice_agent=is_voice_agent,
    )
    user = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None)
    credential = {"data": {"ApiKey": "key", "Url": "https://openrouter.ai/api/v1"}}
    with patch(
        "app.features.langgraph.providers.openrouter_provider.VaultCredentialManager"
    ) as manager:
        manager.return_value.get_vault_credential_secret_by_name.return_value = credential
        return create_openrouter_model(llm_request, user)


def test_openrouter_voice_turn_sends_its_effort():
    assert _openrouter("google/gemini-3.8-flash", is_voice_agent=True).reasoning == {"effort": "low"}


def test_openrouter_home_chat_turn_sends_effort_for_reasoning_families():
    for model in (
        "deepseek/deepseek-r1",
        "qwen/qwq-32b",
        "qwen/qwen3-235b-a22b-thinking-2507",
        "x-ai/grok-4",
        "openai/gpt-5",
        "google/gemini-3.8-flash",
        "anthropic/claude-opus-4-8",
        "anthropic/claude-3-5-sonnet",
    ):
        assert _openrouter(model, effort="medium").reasoning == {"effort": "medium"}


def test_openrouter_home_chat_turn_hides_effort_for_other_models():
    assert _openrouter("meta-llama/llama-3.3-70b-instruct").reasoning is None
    assert _openrouter("deepseek/deepseek-chat").reasoning is None
    assert _openrouter("qwen/qwen3-235b-a22b").reasoning is None
    assert _openrouter("deepseek/deepseek-r1", action="AgentExecution").reasoning is None
