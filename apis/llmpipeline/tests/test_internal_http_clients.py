"""Calls to internal services and provider APIs reuse one keep-alive client.

A fresh TLS connection to the local stack costs ~370 ms per call and blocks the
voice event loop; one pooled client per library keeps it near 3 ms. Provider
APIs pay the same handshake when a client is created inside the call, which is
what the KB embedding path did before. These tests pin the wiring so a later
edit cannot quietly go back to a connection per call.
"""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

from app.core import byok_usage_manager, credit_manager, vault_credential_manager
from app.core.http_clients import async_httpx_client, httpx_client, requests_session
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.litellm.core import credit_utils
from app.features.llm_providers import llm_providers_openai
from app.features.llm_providers.llm_providers_schemas import EmbeddingRequest


class _Response:
    ok = True
    is_success = True
    status_code = 200
    text = ""

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self) -> None:
        return None


class _Session:
    def __init__(self, payload):
        self._payload = payload
        self.gets: list[str] = []
        self.posts: list[str] = []

    def get(self, url, **_):
        self.gets.append(url)
        return _Response(self._payload)

    def post(self, url, **_):
        self.posts.append(url)
        return _Response(self._payload)


class _OpenAIClient:
    def __init__(self, payload):
        self._payload = payload
        self.built_with: dict = {}
        self.embeddings = SimpleNamespace(create=self._create)

    async def _create(self, **_):
        return SimpleNamespace(model_dump=lambda **__: self._payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


def test_sessions_are_shared_across_calls():
    assert requests_session() is requests_session()
    assert httpx_client() is httpx_client()
    assert async_httpx_client() is async_httpx_client()


def test_shared_requests_session_drops_cookies_between_calls():
    session = requests_session()
    session.cookies.set("tenant", "a")

    assert requests_session().cookies.get("tenant") is None


def test_openai_embeddings_reach_the_credential_url_through_the_library(monkeypatch):
    client = _OpenAIClient(
        {
            "data": [{"embedding": [0.25, 0.5]}],
            "usage": {"total_tokens": 3},
        }
    )
    monkeypatch.setattr(
        llm_providers_openai,
        "build_client",
        lambda api_key, base_url, timeout: client.built_with.update(api_key=api_key, base_url=base_url) or client,
    )
    monkeypatch.setattr(llm_providers_openai, "is_byok", lambda name: True)
    monkeypatch.setattr(
        llm_providers_openai.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda self, **_: {
            "data": {"ApiKey": "key", "Url": "https://provider.test/v1"}
        },
    )
    monkeypatch.setattr(
        llm_providers_openai.OpenAIProvider,
        "_build_embedding_byok_usage",
        lambda self, *_: None,
    )
    user = User(
        user_id=uuid4(),
        username="user",
        roles=[],
        tenant_id=uuid4(),
        access_token="token",
    )
    request = EmbeddingRequest(
        provider="openai",
        model="text-embedding-3-small",
        input="hello",
        action="AgentExecution",
        credential_name="credential",
    )

    response = asyncio.run(
        llm_providers_openai.OpenAIProvider().generate_embeddings(request, user)
    )

    assert response.status == "completed"
    assert response.embeddings == [[0.25, 0.5]]
    assert client.built_with == {"api_key": "key", "base_url": "https://provider.test/v1"}


def test_vault_credentials_use_the_shared_session(monkeypatch):
    VaultCredentialManager.clear_cache()
    session = _Session({"data": {"Name": "credential", "ApiKey": "key"}})
    monkeypatch.setattr(vault_credential_manager, "requests_session", lambda: session)

    credential = VaultCredentialManager().get_vault_credential_secret_by_name(
        "credential",
        jwt="token",
    )

    assert credential == {"Name": "credential", "ApiKey": "key"}
    assert session.gets == [
        f"{VaultCredentialManager().api_url}/decrypted-data/by-name/credential"
    ]


def test_vault_credential_lookup_is_cached_until_cleared(monkeypatch):
    VaultCredentialManager.clear_cache()
    session = _Session({"data": {"Name": "cached", "ApiKey": "key"}})
    monkeypatch.setattr(vault_credential_manager, "requests_session", lambda: session)
    manager = VaultCredentialManager()

    first = manager.get_vault_credential_secret_by_name("cached", jwt="token")
    second = manager.get_vault_credential_secret_by_name("cached", jwt="token")
    VaultCredentialManager.clear_cache()
    third = manager.get_vault_credential_secret_by_name("cached", jwt="token")

    assert first == second == third == {"Name": "cached", "ApiKey": "key"}
    assert len(session.gets) == 2


def test_credit_check_and_usage_post_use_the_shared_session(monkeypatch):
    session = _Session({"data": {"availableCredits": 100}})
    monkeypatch.setattr(credit_manager, "requests_session", lambda: session)

    manager = credit_manager.CreditManagerService()
    assert manager.has_sufficient_credits("openai", "token") is True
    manager.post_credit_usage("openai", [{"RefId": None}], "token")

    assert session.gets == [f"{manager.api_url}/available-credits"]
    assert session.posts == [f"{manager.api_url}/bulk"]


def test_byok_usage_post_uses_the_shared_session(monkeypatch):
    session = _Session({"data": None})
    monkeypatch.setattr(byok_usage_manager, "requests_session", lambda: session)

    manager = byok_usage_manager.ByokUsageManager()
    manager.post_byok_usage("openai", [{"RefId": None}], "token")

    assert session.posts == [f"{manager.api_url}/bulk"]


def test_fixed_credits_lookup_uses_the_shared_client(monkeypatch):
    session = _Session({"data": None})
    monkeypatch.setattr(credit_utils, "httpx_client", lambda: session)

    ref_id = "ac97ee9c-0bac-4822-8735-32678a36e310"

    assert credit_utils.agent_has_fixed_credits(ref_id, "token") is False
    assert session.gets == [
        f"{credit_utils.workspace_api_url()}/execution/agent/{ref_id}/fixed-credits"
    ]
