"""Custom-tool credential overrides are only honoured for Home chat.

The Home chat catalog is built server-side by the Workspace API, which resolves
each entry to the caller's own credential. A shared agent flow must not repoint
a custom tool's credential to the runner's credential.
"""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

from app.features.langgraph.tools import tool_resolver
from app.features.llm_providers.llm_providers_schemas import LLMRequest, ToolConfig


def _request(action: str) -> LLMRequest:
    return LLMRequest(
        provider="openai",
        model="gpt-4o",
        input="weather in Berlin",
        action=action,
        tool_config=[
            ToolConfig(
                tool="weather",
                source="custom",
                credential_id="personal-id",
                credential_name="personal-weather",
                actions=[],
            )
        ],
    )


def _run(monkeypatch, action: str):
    captured = {}

    async def fake_load(**kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr(tool_resolver, "load_custom_tools", fake_load)
    user = SimpleNamespace(
        tenant_id=uuid4(),
        access_token="token",
        env_type="dev",
        space_id=None,
    )

    class Registry:
        def register_many(self, tools):
            pass

    asyncio.run(
        tool_resolver.register_configured_custom_tools(
            _request(action), user, object(), Registry()
        )
    )
    return captured


def test_landing_chat_passes_the_server_resolved_credential_override(monkeypatch):
    captured = _run(monkeypatch, "LandingChat")

    assert captured["credential_overrides"] == {
        "weather": ("personal-id", "personal-weather")
    }


def test_agent_execution_keeps_the_tools_own_credential(monkeypatch):
    captured = _run(monkeypatch, "AgentExecution")

    assert captured["credential_overrides"] == {}
