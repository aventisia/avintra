import jwt
import pytest
from unittest.mock import MagicMock, patch

from app.core.config import settings
from app.core.vault_credential_manager import VaultCredentialManager, clear_platform_credential_cache


@pytest.fixture(autouse=True)
def _fresh_platform_credential_cache():
    clear_platform_credential_cache()
    VaultCredentialManager.clear_cache()
    yield
    clear_platform_credential_cache()
    VaultCredentialManager.clear_cache()


def _fetch(model_call):
    response = MagicMock(ok=True)
    response.json.return_value = {"data": {"apiKey": "x"}}
    with patch("app.core.vault_credential_manager.requests_session") as session:
        get = session.return_value.get
        get.return_value = response
        VaultCredentialManager(api_url="http://x/vault-credential").get_vault_credential_secret_by_name(
            "my-cred", jwt="t", model_call=model_call
        )
    return get.call_args.kwargs["headers"]


def _decode(token):
    base = f"https://{settings.APP_BASE_URL}"
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS512"], audience=f"{base}/model-credential", issuer=base)


def test_no_token_by_default():
    assert "X-Model-Call-Token" not in _fetch(False)


def test_token_for_model_call():
    token = _fetch(True)["X-Model-Call-Token"]
    base = f"https://{settings.APP_BASE_URL}"
    claims = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS512"], audience=f"{base}/model-credential", issuer=base)
    assert claims["cred"] == "my-cred"
    assert 0 < claims["exp"] - claims["iat"] <= 60


def _fetch_listing():
    response = MagicMock(ok=True)
    response.json.return_value = {"data": {"apiKey": "x"}}
    with patch("app.core.vault_credential_manager.requests_session") as session:
        get = session.return_value.get
        get.return_value = response
        VaultCredentialManager(api_url="http://x/vault-credential").get_vault_credential_secret_by_name(
            "my-cred", jwt="t", tenant_id="tenant-1", list_models=True
        )
    return get


def test_listing_token_carries_listing_claim():
    claims = _decode(_fetch_listing().call_args.kwargs["headers"]["X-Model-Call-Token"])
    assert claims["lst"] is True
    assert claims["cred"] == "my-cred"


def test_model_call_token_has_no_listing_claim():
    assert "lst" not in _decode(_fetch(True)["X-Model-Call-Token"])


def test_listing_lookup_is_not_served_to_a_model_call_from_the_cache():
    VaultCredentialManager.clear_cache()
    _fetch_listing()
    response = MagicMock(ok=True)
    response.json.return_value = {"data": {"apiKey": "x"}}
    with patch("app.core.vault_credential_manager.requests_session") as session:
        get = session.return_value.get
        get.return_value = response
        VaultCredentialManager(api_url="http://x/vault-credential").get_vault_credential_secret_by_name(
            "my-cred", jwt="t", tenant_id="tenant-1", model_call=True
        )
    assert get.called
    VaultCredentialManager.clear_cache()


def _platform_fetch(status=200, body=None):
    clear_platform_credential_cache()
    response = MagicMock(ok=status < 400, status_code=status)
    response.json.return_value = body if body is not None else {"data": {"ApiKey": "x"}}
    with patch("app.core.vault_credential_manager.requests.get", return_value=response) as get:
        result = VaultCredentialManager(api_url="http://x/vault-credential").get_platform_model_credential(
            "openai", jwt="t", env_type="prod", tenant_id="tenant-1", space_id="space-1"
        )
    return result, get


def test_platform_credential_token_carries_platform_claim():
    result, get = _platform_fetch()
    headers = get.call_args.kwargs["headers"]
    base = f"https://{settings.APP_BASE_URL}"
    claims = jwt.decode(headers["X-Model-Call-Token"], settings.JWT_SECRET_KEY, algorithms=["HS512"], audience=f"{base}/model-credential", issuer=base)

    assert result == {"ApiKey": "x"}
    assert claims["cred"] == "platform:openai"
    assert get.call_args.args[0] == "http://x/vault-credential/platform-model-credential/openai"
    assert headers["Authorization"] == "Bearer t"
    assert headers["X-Env-Type"] == "prod"
    assert headers["X-Tenant-Id"] == "tenant-1"
    assert headers["X-Space-Id"] == "space-1"


def test_platform_credential_not_found_returns_none():
    assert _platform_fetch(status=404)[0] is None
    assert _platform_fetch(body={"data": None})[0] is None


def test_platform_credential_backend_error_returns_none():
    assert _platform_fetch(status=500)[0] is None
    with patch("app.core.vault_credential_manager.requests.get", side_effect=RuntimeError("down")):
        assert VaultCredentialManager(api_url="http://x/vault-credential").get_platform_model_credential("openai", jwt="t") is None


def test_model_call_token_carries_tenant_claim():
    response = MagicMock(ok=True)
    response.json.return_value = {"data": {"apiKey": "x"}}
    with patch("app.core.vault_credential_manager.requests_session") as session:
        get = session.return_value.get
        get.return_value = response
        VaultCredentialManager(api_url="http://x/vault-credential").get_vault_credential_secret_by_name(
            "my-cred", jwt="t", tenant_id="tenant-1", model_call=True
        )
    assert _decode(get.call_args.kwargs["headers"]["X-Model-Call-Token"])["tid"] == "tenant-1"


def test_platform_credential_token_carries_tenant_claim_and_is_short_lived():
    _, get = _platform_fetch()
    claims = _decode(get.call_args.kwargs["headers"]["X-Model-Call-Token"])
    assert claims["tid"] == "tenant-1"
    assert 0 < claims["exp"] - claims["iat"] <= 30


def test_platform_lookup_uses_a_short_timeout():
    _, get = _platform_fetch()
    assert get.call_args.kwargs["timeout"] == (2, 5)


def _manager_get(manager, **kwargs):
    return manager.get_platform_model_credential("openai", jwt="t", env_type="prod", tenant_id="tenant-1", **kwargs)


def test_platform_credential_is_cached_per_tenant():
    response = MagicMock(ok=True, status_code=200)
    response.json.return_value = {"data": {"ApiKey": "x"}}
    manager = VaultCredentialManager(api_url="http://x/vault-credential")
    with patch("app.core.vault_credential_manager.requests.get", return_value=response) as get:
        assert _manager_get(manager) == {"ApiKey": "x"}
        assert _manager_get(manager) == {"ApiKey": "x"}
        assert get.call_count == 1
        manager.get_platform_model_credential("openai", jwt="t", env_type="prod", tenant_id="tenant-2")
        assert get.call_count == 2


def test_platform_credential_not_found_is_cached():
    manager = VaultCredentialManager(api_url="http://x/vault-credential")
    with patch("app.core.vault_credential_manager.requests.get", return_value=MagicMock(ok=False, status_code=404)) as get:
        assert _manager_get(manager) is None
        assert _manager_get(manager) is None
        assert get.call_count == 1


def _get_after(manager, clock, seconds):
    clock[0] += seconds
    return _manager_get(manager)


def test_platform_credential_cache_expires():
    manager = VaultCredentialManager(api_url="http://x/vault-credential")
    response = MagicMock(ok=True, status_code=200)
    response.json.return_value = {"data": {"ApiKey": "x"}}
    clock = [100.0]
    with patch("app.core.vault_credential_manager.requests.get", return_value=response) as get, \
            patch("app.core.vault_credential_manager.time.monotonic", side_effect=lambda: clock[0]):
        _get_after(manager, clock, 0)
        _get_after(manager, clock, 29)
        assert get.call_count == 1
        _get_after(manager, clock, 2)
        assert get.call_count == 2


def test_platform_lookup_failure_is_only_cached_briefly():
    manager = VaultCredentialManager(api_url="http://x/vault-credential")
    clock = [100.0]
    with patch("app.core.vault_credential_manager.requests.get", side_effect=RuntimeError("down")) as get, \
            patch("app.core.vault_credential_manager.time.monotonic", side_effect=lambda: clock[0]):
        _get_after(manager, clock, 0)
        _get_after(manager, clock, 4)
        assert get.call_count == 1
        _get_after(manager, clock, 2)
        assert get.call_count == 2
