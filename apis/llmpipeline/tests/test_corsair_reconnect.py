"""Home chat reconnects: server-picked credentials and expired-connection markers.

Landing turns resolve the credential server-side and send its id; a browser-sent
name must never win. When Corsair reports that the account needs consent again,
the tool result carries a reconnect marker the UI turns into a Reconnect card.

Run from ``apis/llmpipeline``:

    ENV=local ./venv/bin/python -m pytest tests/test_corsair_reconnect.py -q
"""

import asyncio
from uuid import uuid4

from langchain_core.messages import ToolMessage

from app.features.auth.authenticated_user import User
from app.features.langgraph.services.chat_service import (
    _reconnect_credential_scope,
    _tool_status,
)
from app.features.langgraph.tools import tool_executor as executor_module
from app.features.langgraph.tools.tool_executor import ToolExecutor
from app.features.llm_providers.llm_providers_schemas import (
    LLMRequest,
    ToolAction,
    ToolConfig,
)
from app.features.llm_providers.services import corsair_sidecar_service as service


def _request(action: str | None = None) -> LLMRequest:
    values = dict(
        provider="openai",
        model="gpt-4o",
        input="list my issues",
        tool_config=[
            ToolConfig(
                tool="github",
                credential_name="forged-name",
                actions=[ToolAction(action="api.issues.list", approval="auto")],
            )
        ],
    )
    if action is not None:
        values["action"] = action
    return LLMRequest(**values)


def _user() -> User:
    return User(
        user_id=uuid4(),
        username="u",
        roles=["TU"],
        tenant_id=uuid4(),
        access_token="token",
    )


def test_landing_turn_never_resolves_a_credential_by_name(monkeypatch):
    looked_up: list[str] = []
    monkeypatch.setattr(
        service,
        "_resolve_credential_id_by_name",
        lambda name, user: looked_up.append(name) or "credential-from-name",
    )

    assert (
        asyncio.run(
            service._resolve_corsair_credential_id(
                "github.api.issues.list", _request("LandingChat"), _user()
            )
        )
        is None
    )
    assert looked_up == []


def test_agent_turn_keeps_the_by_name_fallback(monkeypatch):
    monkeypatch.setattr(
        service,
        "_resolve_credential_id_by_name",
        lambda name, user: "credential-from-name",
    )

    assert (
        asyncio.run(
            service._resolve_corsair_credential_id(
                "github.api.issues.list", _request(), _user()
            )
        )
        == "credential-from-name"
    )


def test_landing_turn_uses_the_server_sent_credential_id(monkeypatch):
    async def fake_authorize(credential_id, user):
        return credential_id

    monkeypatch.setattr(service, "_authorize_credential_id", fake_authorize)
    request = _request("LandingChat")
    request.tool_config[0].credential_name = None
    request.tool_config[0].credential_id = str(uuid4())
    request.tool_config[0].user_tool_id = "user-tool-1"

    assert (
        asyncio.run(
            service._resolve_corsair_credential_id(
                "github.api.issues.list", request, _user()
            )
        )
        == request.tool_config[0].credential_id
    )



def test_expired_connection_becomes_a_reconnect_marker(monkeypatch):
    async def fake_invoke(*args, **kwargs):
        raise service.CorsairSidecarServiceError(
            "revoked",
            response_body={"needsConnect": True},
            credential_id="credential-1",
            credential_scope="User",
        )

    monkeypatch.setattr(executor_module, "invoke_corsair_tool", fake_invoke)

    executor = ToolExecutor([], _request("LandingChat"), _user())
    result = asyncio.run(
        executor._corsair("github_api_issues_list", {}, "tool-call-1")
    )

    assert isinstance(result, ToolMessage)
    assert result.status == "error"
    assert result.additional_kwargs["worc_reconnect"]["credential_id"] == "credential-1"
    assert result.additional_kwargs["worc_reconnect"]["scope"] == "User"
    assert _tool_status(result) == "reconnect_required"
    assert _reconnect_credential_scope(result) == "User"


def test_shared_connection_reconnect_marker_has_no_user_scope(monkeypatch):
    async def fake_invoke(*args, **kwargs):
        raise service.CorsairSidecarServiceError(
            "revoked",
            response_body={"needsConnect": True},
            credential_id="credential-2",
        )

    monkeypatch.setattr(executor_module, "invoke_corsair_tool", fake_invoke)

    executor = ToolExecutor([], _request("LandingChat"), _user())
    result = asyncio.run(
        executor._corsair("github_api_issues_list", {}, "tool-call-2")
    )

    assert _tool_status(result) == "reconnect_required"
    assert _reconnect_credential_scope(result) is None


def test_personal_credential_flag_is_read_from_tool_config():
    request = _request("LandingChat")
    request.tool_config[0].credential_name = None
    request.tool_config[0].credential_id = "server-credential"
    request.tool_config[0].credential_personal = True

    assert service._resolve_corsair_credential_personal(
        "github.api.issues.list", request
    )


def test_other_sidecar_errors_stay_plain_errors(monkeypatch):
    async def fake_invoke(*args, **kwargs):
        raise service.CorsairSidecarServiceError("boom", response_body={"error": "boom"})

    monkeypatch.setattr(executor_module, "invoke_corsair_tool", fake_invoke)

    executor = ToolExecutor([], _request("LandingChat"), _user())
    result = asyncio.run(executor._corsair("github_api_issues_list", {}, "tool-call-2"))

    assert result.status == "error"
    assert _tool_status(result) == "error"
    assert "worc_reconnect" not in result.additional_kwargs


def test_provider_error_classification_is_opt_in_for_landing_connectors(monkeypatch):
    payloads: list[dict] = []

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"success": True, "data": {}}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, headers=None):
            payloads.append(json)
            return FakeResponse()

    monkeypatch.setattr(service.httpx, "AsyncClient", FakeClient)

    async def fake_authorize(credential_id, user):
        return credential_id

    monkeypatch.setattr(service, "_authorize_credential_id", fake_authorize)

    landing = _request("LandingChat")
    landing.tool_config[0].credential_name = None
    landing.tool_config[0].credential_id = "server-credential"
    landing.tool_config[0].user_tool_id = "user-tool-1"
    asyncio.run(
        service.invoke_corsair_tool(
            "github.api.issues.list", {}, landing, _user()
        )
    )

    agent = _request()
    agent.tool_config[0].credential_name = None
    agent.tool_config[0].credential_id = str(uuid4())
    asyncio.run(
        service.invoke_corsair_tool(
            "github.api.issues.list", {}, agent, _user()
        )
    )

    assert payloads[0]["classifyProviderErrors"] is True
    assert payloads[1]["classifyProviderErrors"] is False
