"""Unit tests for the LLM provider v2 credential resolver.

These tests exercise `resolve_credentials` in isolation by mocking the
`VaultCredentialManager` so no outbound HTTP call to the .NET WorkspaceAPIs is made.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.litellm.core.credit_utils import should_record_byok
from app.features.litellm.core.credentials import (
    is_byok,
    resolve_credential_name,
    resolve_credentials,
    resolve_platform_api_credentials,
)
from app.features.litellm.core.schemas import LLMGenerationRequest


@pytest.fixture(autouse=True)
def _no_platform_credential():
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager.get_platform_model_credential",
        return_value=None,
    ) as lookup:
        yield lookup


class _FakeUser:
    """Minimal stand-in for the authenticated user carrying a JWT."""

    def __init__(
        self,
        access_token: str = "fake-jwt",
        env_type: str = "dev",
        tenant_id: str | None = None,
        space_id: str | None = None,
    ):
        self.access_token = access_token
        self.env_type = env_type
        self.tenant_id = tenant_id
        self.space_id = space_id


def _credential_data(payload: dict) -> dict:
    """Wrap a decrypted Data payload the way VaultCredentialManager returns it."""
    return {"data": payload}


def test_blank_credential_returns_platform_credentials():
    """No credential (null or whitespace) must return platform credentials from settings."""
    for credential_name in (None, "", "   "):
        result = resolve_credentials("openai", credential_name, _FakeUser())
        assert result.kwargs.get("api_key") == settings.OPENAI_API_KEY
        assert result.kwargs.get("api_base") == settings.OPENAI_API_URL
        assert result.uses_platform_credentials is True


def test_blank_credential_never_requires_a_credential():
    """A request with no credential is the platform path, never an error."""
    result = resolve_credentials("openai", None, _FakeUser())
    assert result.uses_platform_credentials is True
    assert result.credential_name is None


def test_byok_gate_is_derived_from_credential_name_only():
    """BYOK is decided by the credential name alone; padding is ignored."""
    assert is_byok(None) is False
    assert is_byok("   ") is False
    assert is_byok("  abc  ") is True
    assert should_record_byok("  abc  ") is True
    assert should_record_byok("") is False


def test_credential_name_is_trimmed_before_vault_lookup():
    """A padded credential name is trimmed before the vault lookup and attribution."""
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        vault = mock_vault_cls.return_value
        vault.get_vault_credential_secret_by_name.return_value = _credential_data(
            {"ApiKey": "sk-test", "Url": "https://api.openai.com/v1"}
        )
        result = resolve_credentials("openai", "  00000000-0000-0000-0000-000000000001  ", _FakeUser())

    assert vault.get_vault_credential_secret_by_name.call_args.kwargs["credential"] == (
        "00000000-0000-0000-0000-000000000001"
    )
    assert result.credential_name == "00000000-0000-0000-0000-000000000001"


def test_byok_vault_lookup_carries_model_binding():
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        vault = mock_vault_cls.return_value
        vault.get_vault_credential_secret_by_name.return_value = _credential_data(
            {"ApiKey": "sk-test", "Url": "https://api.openai.com/v1"}
        )
        resolve_credentials(
            "openai",
            "00000000-0000-0000-0000-000000000001",
            _FakeUser(tenant_id="tenant-1"),
            model="gpt-4o-mini",
            capability="text",
        )

    lookup = vault.get_vault_credential_secret_by_name.call_args.kwargs
    assert lookup["provider"] == "openai"
    assert lookup["model"] == "gpt-4o-mini"
    assert lookup["capability"] == "text"
    assert lookup["list_models"] is False


def test_listing_lookup_does_not_claim_a_model_binding():
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        vault = mock_vault_cls.return_value
        vault.get_vault_credential_secret_by_name.return_value = _credential_data(
            {"ApiKey": "sk-test", "Url": "https://openrouter.ai/api/v1"}
        )
        resolve_credentials(
            "openrouter",
            "my-cred",
            _FakeUser(tenant_id="tenant-1"),
            for_listing=True,
            model="gpt-4o-mini",
            capability="text",
        )

    lookup = vault.get_vault_credential_secret_by_name.call_args.kwargs
    assert lookup["list_models"] is True
    assert lookup["provider"] is None
    assert lookup["model"] is None
    assert lookup["capability"] is None


def test_resolve_credential_name_returns_display_name():
    """The vault display Name is used for attribution instead of the raw id."""
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = {
            "Name": "My OpenAI Key",
            "data": {"ApiKey": "sk-test"},
        }
        assert resolve_credential_name("abc", jwt="fake-jwt") == "My OpenAI Key"


def test_resolve_credential_name_binds_and_falls_back_when_lookup_fails():
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        vault = mock_vault_cls.return_value
        vault.get_vault_credential_secret_by_name.side_effect = RuntimeError("denied")
        assert (
            resolve_credential_name(
                "abc",
                jwt="fake-jwt",
                provider="openai",
                model="gpt-4o-mini",
                capability="text",
            )
            == "abc"
        )

        lookup = vault.get_vault_credential_secret_by_name.call_args.kwargs
        assert lookup["provider"] == "openai"
        assert lookup["model"] == "gpt-4o-mini"
        assert lookup["capability"] == "text"


def test_generation_request_ignores_removed_byok_flag():
    """The removed is_byok_enabled flag is accepted and dropped, credential alone decides BYOK."""
    request = LLMGenerationRequest(
        provider="openai",
        model="gpt-4o-mini",
        input="hi",
        is_byok_enabled=False,
    )
    assert is_byok(request.credential_name) is False
    assert not hasattr(request, "is_byok_enabled")


def test_removed_byok_flag_true_is_warned_on_generation_requests(caplog):
    """An old payload that asked for BYOK must leave a warning before running on platform keys."""
    with caplog.at_level("WARNING", logger="fastapi"):
        LLMGenerationRequest(
            provider="openai",
            model="gpt-4o-mini",
            input="hi",
            is_byok_enabled=True,
        )

    assert "ignoring removed is_byok_enabled" in caplog.text


def test_removed_byok_flag_true_is_warned_on_legacy_provider_requests(caplog):
    from app.features.llm_providers.llm_providers_schemas import LLMRequest

    with caplog.at_level("WARNING", logger="fastapi"):
        LLMRequest(
            provider="openai",
            model="gpt-4o-mini",
            input="hi",
            is_byok_enabled=True,
        )

    assert "ignoring removed is_byok_enabled" in caplog.text


def test_removed_byok_flag_false_does_not_warn(caplog):
    """A false flag is the platform path and stays silent."""
    with caplog.at_level("WARNING", logger="fastapi"):
        LLMGenerationRequest(
            provider="openai",
            model="gpt-4o-mini",
            input="hi",
            is_byok_enabled=False,
        )

    assert "ignoring removed" not in caplog.text


def test_byok_invalid_credentials_raises():
    """A missing/empty vault credential response must raise 400."""
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = None
        with pytest.raises(HTTPException) as exc:
            resolve_credentials("openai", "00000000-0000-0000-0000-000000000001", _FakeUser())
        assert exc.value.status_code == 400


def test_openai_maps_pascalcase_fields():
    """OpenAI-style provider maps ApiKey/Url/ApiVersion to api_key/api_base/api_version."""
    payload = {
        "ApiKey": "sk-test",
        "Url": "https://api.openai.com/v1",
        "ApiVersion": None,
    }
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("openai", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "api_key": "sk-test",
        "api_base": "https://api.openai.com/v1",
    }
    assert result.uses_platform_credentials is False


def test_groq_maps_url_to_api_base():
    """Groq is key-based: ApiKey -> api_key, Url -> api_base."""
    payload = {"ApiKey": "gsk-test", "Url": "https://api.groq.com/openai"}
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("groq", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "api_key": "gsk-test",
        "api_base": "https://api.groq.com/openai",
    }
    assert result.uses_platform_credentials is False


def test_mistral_maps_url_to_api_base():
    """Mistral is key-based: ApiKey -> api_key, Url -> api_base."""
    payload = {"ApiKey": "mistral-test", "Url": "https://api.mistral.ai/v1"}
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("mistral", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "api_key": "mistral-test",
        "api_base": "https://api.mistral.ai/v1",
    }
    assert result.uses_platform_credentials is False


def test_anthropic_byok_url_strips_v1_for_litellm():
    for url in ("https://proxy.example.com/v1", "https://proxy.example.com/v1/"):
        with patch(
            "app.features.litellm.core.credentials.VaultCredentialManager"
        ) as mock_vault_cls:
            mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(
                {"ApiKey": "sk-ant-test", "Url": url}
            )
            result = resolve_credentials("anthropic", "my-cred", _FakeUser())
        assert result.kwargs == {
            "api_key": "sk-ant-test",
            "api_base": "https://proxy.example.com",
        }


def test_platform_anthropic_credentials_strip_v1_for_litellm(_no_platform_credential, monkeypatch):
    monkeypatch.setattr(settings, "CLAUDE_API_URL", "https://api.anthropic.com/v1")
    result = resolve_credentials("anthropic", None, _FakeUser())
    assert result.kwargs["api_base"] == "https://api.anthropic.com"

    _no_platform_credential.return_value = {
        "data": {"ApiKey": "platform-key", "Url": "https://platform.example.com/anthropic/v1/"}
    }
    result = resolve_credentials("anthropic", None, _FakeUser())

    assert result.kwargs == {
        "api_key": "platform-key",
        "api_base": "https://platform.example.com/anthropic",
    }


def test_anthropic_litellm_base_url_has_no_duplicate_v1():
    from litellm.litellm_core_utils.url_utils import ensure_api_route

    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(
            {"ApiKey": "sk-ant-test", "Url": "https://proxy.example.com/v1"}
        )
        result = resolve_credentials("anthropic", "my-cred", _FakeUser())

    complete_url = ensure_api_route(result.kwargs["api_base"], "v1/messages")
    assert complete_url == "https://proxy.example.com/v1/messages"


def test_bedrock_maps_aws_fields_and_no_api_key():
    """Bedrock must map AWS fields and must NOT set api_key."""
    payload = {
        "AccessKeyId": "AKIA-test",
        "SecretAccessKey": "secret",
        "Region": "us-east-1",
        "SessionToken": "session-token",
    }
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("bedrock", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "aws_access_key_id": "AKIA-test",
        "aws_secret_access_key": "secret",
        "aws_region_name": "us-east-1",
        "aws_session_token": "session-token",
    }
    assert "api_key" not in result.kwargs
    assert result.uses_platform_credentials is False


def test_bedrock_omits_session_token_when_absent():
    """Bedrock without a session token must omit aws_session_token."""
    payload = {
        "AccessKeyId": "AKIA-test",
        "SecretAccessKey": "secret",
        "Region": "us-east-1",
        "SessionToken": "",
    }
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("bedrock", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "aws_access_key_id": "AKIA-test",
        "aws_secret_access_key": "secret",
        "aws_region_name": "us-east-1",
    }
    assert "aws_session_token" not in result.kwargs
    assert result.uses_platform_credentials is False


def test_host_fallback_for_api_base():
    """Providers that expose Host (e.g. Gemini) fall back to Host for api_base."""
    payload = {"ApiKey": "gemini-test", "Host": "https://generativelanguage.googleapis.com"}
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("gemini", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "api_key": "gemini-test",
        "api_base": "https://generativelanguage.googleapis.com",
    }
    assert result.uses_platform_credentials is False


def test_vertex_maps_service_account_fields():
    """Vertex AI maps ProjectId/Location/ServiceAccountJson to vertex_* kwargs."""
    payload = {
        "ProjectId": "my-project",
        "Location": "us-central1",
        "ServiceAccountJson": '{"type":"service_account"}',
    }
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("vertex_ai", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "vertex_project": "my-project",
        "vertex_location": "us-central1",
        "vertex_credentials": '{"type":"service_account"}',
    }
    assert "api_key" not in result.kwargs
    assert result.uses_platform_credentials is False


def test_azure_maps_endpoint_and_version():
    """Azure maps ApiKey/Endpoint/ApiVersion to api_key/api_base/api_version."""
    payload = {
        "ApiKey": "az-key",
        "Endpoint": "https://my-resource.openai.azure.com",
        "ApiVersion": "2024-06-01",
    }
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("azure", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "api_key": "az-key",
        "api_base": "https://my-resource.openai.azure.com",
        "api_version": "2024-06-01",
    }
    assert result.uses_platform_credentials is False


def test_watsonx_maps_project_and_region():
    """WatsonX maps ApiKey/ProjectId/Region to watsonx_* kwargs."""
    payload = {
        "ApiKey": "wx-key",
        "ProjectId": "proj-123",
        "Region": "us-south",
    }
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager"
    ) as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(payload)
        result = resolve_credentials("watsonx", "00000000-0000-0000-0000-000000000001", _FakeUser())
    assert result.kwargs == {
        "api_key": "wx-key",
        "watsonx_project_id": "proj-123",
        "watsonx_region": "us-south",
    }
    assert result.uses_platform_credentials is False


def test_platform_credential_wins_over_settings(_no_platform_credential):
    """A platform vault credential for the provider replaces the settings keys, still on platform credits."""
    _no_platform_credential.return_value = {"data": {"ApiKey": "platform-key", "Url": "https://platform.example/v1"}}
    user = _FakeUser(tenant_id="tenant-1", space_id="space-1", env_type="prod")

    result = resolve_credentials("openai", None, user)

    assert result.kwargs == {"api_key": "platform-key", "api_base": "https://platform.example/v1"}
    assert result.uses_platform_credentials is True
    assert result.credential_name is None
    assert _no_platform_credential.call_args.kwargs == {
        "provider": "openai",
        "jwt": "fake-jwt",
        "env_type": "prod",
        "tenant_id": "tenant-1",
        "space_id": "space-1",
    }


def test_missing_platform_credential_falls_back_to_settings():
    result = resolve_credentials("openai", None, _FakeUser())

    assert result.kwargs.get("api_key") == settings.OPENAI_API_KEY
    assert result.uses_platform_credentials is True


def test_platform_lookup_backend_error_falls_back_to_settings():
    """The manager swallows backend failures and returns None, so the model call keeps the settings keys."""
    response = MagicMock(ok=False, status_code=500)
    with patch(
        "app.features.litellm.core.credentials.VaultCredentialManager.get_platform_model_credential",
        VaultCredentialManager.get_platform_model_credential,
    ), patch("app.core.vault_credential_manager.requests.get", return_value=response):
        result = resolve_credentials("openai", None, _FakeUser())

    assert result.kwargs.get("api_key") == settings.OPENAI_API_KEY
    assert result.uses_platform_credentials is True


def test_platform_lookup_skipped_without_access_token(_no_platform_credential):
    resolve_credentials("openai", None, _FakeUser(access_token=""))

    _no_platform_credential.assert_not_called()


def test_byok_does_not_consult_platform_credential(_no_platform_credential):
    with patch("app.features.litellm.core.credentials.VaultCredentialManager") as mock_vault_cls:
        mock_vault_cls.return_value.get_vault_credential_secret_by_name.return_value = _credential_data(
            {"ApiKey": "byok-key"}
        )
        result = resolve_credentials("openai", "my-cred", _FakeUser())

    assert result.kwargs == {"api_key": "byok-key"}
    assert result.uses_platform_credentials is False
    _no_platform_credential.assert_not_called()


def test_platform_credential_with_blank_api_key_falls_back_to_settings(_no_platform_credential):
    _no_platform_credential.return_value = {"data": {"ApiKey": "", "Url": "https://tenant.example/v1"}}
    result = resolve_credentials("openai", None, _FakeUser())
    assert result.kwargs.get("api_key") == settings.OPENAI_API_KEY
    assert result.kwargs.get("api_base") == settings.OPENAI_API_URL


def test_platform_lookup_uses_the_normalized_provider_name(_no_platform_credential):
    _no_platform_credential.return_value = {"data": {"ApiKey": "platform-gemini-key"}}
    result = resolve_credentials("gemini", None, _FakeUser(tenant_id="tenant-1"))
    assert result.kwargs["api_key"] == "platform-gemini-key"
    assert _no_platform_credential.call_args.kwargs["provider"] == "gemini"


def test_langgraph_platform_credentials_prefer_the_platform_credential(_no_platform_credential):
    _no_platform_credential.return_value = {"data": {"ApiKey": "platform-key", "Url": "https://platform.example/v1"}}
    assert resolve_platform_api_credentials("openai", _FakeUser()) == ("platform-key", "https://platform.example/v1")


def test_langgraph_platform_credential_without_url_uses_the_settings_url(_no_platform_credential):
    _no_platform_credential.return_value = {"data": {"ApiKey": "platform-key"}}
    assert resolve_platform_api_credentials("anthropic", _FakeUser()) == ("platform-key", settings.CLAUDE_API_URL)


@pytest.mark.parametrize("provider,key_attr,url_attr", [
    ("openai", "OPENAI_API_KEY", "OPENAI_API_URL"),
    ("anthropic", "CLAUDE_API_KEY", "CLAUDE_API_URL"),
    ("gemini", "GEMINI_API_KEY", "GEMINI_API_URL"),
    ("openrouter", "OPENROUTER_API_KEY", "OPENROUTER_API_URL"),
])
def test_langgraph_platform_credentials_fall_back_to_settings(provider, key_attr, url_attr):
    assert resolve_platform_api_credentials(provider, _FakeUser()) == (getattr(settings, key_attr), getattr(settings, url_attr))
