"""A request-supplied connector credential id must be authorized before use.

The sidecar runs a tool as whatever ``connectionId`` it receives, so the pipeline
confirms the caller's access through the Workspace API and refuses on any failure.

Run from ``apis/llmpipeline``:

    ENV=local ./venv/bin/python -m pytest tests/test_corsair_credential_authorization.py -q
"""

import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from app.features.auth.authenticated_user import User
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.llm_providers.services import corsair_sidecar_service as service

_TOOL = "github.api.issues.list"
_INVOKE_PATH = "/api/corsair/invoke"
_VAULT_PATH = "/api/vault-credential/decrypted-data/"


class _Network:
    """Answers both the Workspace API and the sidecar, recording every request."""

    def __init__(self, vault):
        self._vault = vault
        self.vault_requests: list[httpx.Request] = []
        self.invocations: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(_INVOKE_PATH):
            self.invocations.append(json.loads(request.content))
            return httpx.Response(200, json={"success": True, "data": "ok"})
        assert _VAULT_PATH in request.url.path
        self.vault_requests.append(request)
        if isinstance(self._vault, Exception):
            raise self._vault
        return self._vault


@pytest.fixture
def network(monkeypatch):
    client = httpx.AsyncClient

    def install(vault) -> _Network:
        handler = _Network(vault)
        monkeypatch.setattr(
            httpx,
            "AsyncClient",
            lambda **kwargs: client(transport=httpx.MockTransport(handler)),
        )
        return handler

    return install


def _user() -> User:
    return User(
        user_id=uuid4(),
        username="u",
        roles=["TU"],
        tenant_id=uuid4(),
        access_token="caller-token",
        space_id="caller-space",
        env_type="prod",
    )


def _request(action: str = "AgentExecution", **credential) -> LLMRequest:
    return LLMRequest.model_validate(
        {
            "provider": "openai",
            "model": "gpt-4o",
            "input": "list my issues",
            "action": action,
            "tool_config": [
                {
                    "tool": "github",
                    "actions": [{"action": "api.issues.list", "approval": "auto"}],
                    **credential,
                }
            ],
        }
    )


def _invoke(request: LLMRequest, user: User | None = None) -> dict:
    return asyncio.run(service.invoke_corsair_tool(_TOOL, {}, request, user or _user()))


def _granted(**fields) -> httpx.Response:
    return httpx.Response(200, json={"data": {"name": "github", **fields}, "statusCode": 200})


@pytest.mark.parametrize("action", ["AgentExecution", "LandingChat"])
def test_credential_the_caller_cannot_access_never_reaches_the_sidecar(network, action):
    net = network(httpx.Response(400, text="You do not have access to view this credential."))

    with pytest.raises(service.CorsairSidecarServiceError) as error:
        _invoke(_request(action, credential_id=str(uuid4())))

    assert str(error.value) == service.CREDENTIAL_UNAVAILABLE_MESSAGE
    assert error.value.credential_id is None
    assert len(net.vault_requests) == 1
    assert net.invocations == []


def test_refused_id_does_not_fall_back_to_the_credential_name(network, monkeypatch):
    net = network(httpx.Response(400, text="Credential not found."))
    looked_up: list[str] = []
    monkeypatch.setattr(
        service,
        "_resolve_credential_id_by_name",
        lambda name, user: looked_up.append(name) or str(uuid4()),
    )

    with pytest.raises(service.CorsairSidecarServiceError):
        _invoke(_request(credential_id=str(uuid4()), credential_name="github"))

    assert looked_up == []
    assert net.invocations == []


@pytest.mark.parametrize("credential_id", ["not-a-uuid", "../by-name/github", "%2e%2e/x"])
def test_malformed_id_is_refused_without_any_request(network, credential_id):
    net = network(_granted())

    with pytest.raises(service.CorsairSidecarServiceError):
        _invoke(_request(credential_id=credential_id))

    assert net.vault_requests == []
    assert net.invocations == []


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("workspace down"),
        httpx.ReadTimeout("workspace slow"),
        httpx.Response(502, text="bad gateway"),
        httpx.Response(200, json={"data": None}),
        httpx.Response(200, text="<html>not json</html>"),
    ],
    ids=["connect-error", "timeout", "server-error", "empty-data", "not-json"],
)
def test_unconfirmed_access_is_refused(network, failure):
    net = network(failure)

    with pytest.raises(service.CorsairSidecarServiceError) as error:
        _invoke(_request(credential_id=str(uuid4())))

    assert str(error.value) == service.CREDENTIAL_CHECK_FAILED_MESSAGE
    assert net.invocations == []


def test_disabled_credential_is_refused(network):
    net = network(_granted(isDisabled=True))

    with pytest.raises(service.CorsairSidecarServiceError):
        _invoke(_request(credential_id=str(uuid4())))

    assert net.invocations == []


@pytest.mark.parametrize("action", ["AgentExecution", "LandingChat"])
def test_confirmed_credential_is_checked_as_the_caller_and_used(network, action):
    net = network(_granted(isDisabled=False))
    credential_id = str(uuid4())

    assert _invoke(_request(action, credential_id=credential_id.upper()))["success"] is True

    (check,) = net.vault_requests
    assert check.url.path.endswith(f"{_VAULT_PATH}{credential_id}")
    assert "/api/api/" not in check.url.path
    assert check.headers["Authorization"] == "Bearer caller-token"
    assert check.headers["X-Space-Id"] == "caller-space"
    assert check.headers["X-Env-Type"] == "prod"
    assert [call["connectionId"] for call in net.invocations] == [credential_id]


def test_by_name_credential_keeps_its_own_lookup(network, monkeypatch):
    net = network(httpx.Response(401))
    credential_id = str(uuid4())
    monkeypatch.setattr(
        service, "_resolve_credential_id_by_name", lambda name, user: credential_id
    )

    assert _invoke(_request(credential_name="github"))["success"] is True

    assert net.vault_requests == []
    assert [call["connectionId"] for call in net.invocations] == [credential_id]
