# Credential resolution for the LiteLLM feature.
#
# Shared by every capability (text_generation, embeddings, stt, tts) so the
# BYOK-vs-env decision is a single source of truth. Extracted from the former
# `litellm_service.py` so the transport layer stays a pure LiteLLM wrapper and
# each capability folder can reuse the same credential logic.
from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import HTTPException

from app.core.config import settings
from app.core.logger import logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User


@dataclass
class CredentialResolution:
    """Result of resolving credentials for a provider call.

    Attributes:
        kwargs: Provider-aware kwargs to spread into the LiteLLM call. Empty
            when using environment credentials (LiteLLM reads its own env vars).
        uses_platform_credentials: True when the request runs on the platform's
            environment credentials (non-BYOK), so platform credits apply.
            False when the caller supplied their own (BYOK) credentials.
        credential_name: The display name of the BYOK vault credential
            (None when not BYOK).
    """
    kwargs: dict = field(default_factory=dict)
    uses_platform_credentials: bool = True
    credential_name: str | None = None


def resolve_credentials(
    provider: str,
    credential_name: str | None,
    user: User,
    *,
    for_listing: bool = False,
    model: str | None = None,
    capability: str | None = None,
) -> CredentialResolution:
    """
    Decide which credentials to use for a provider call.

    - A real credential name: fetch those credentials from the vault credential
      and use them exclusively — never the env. The request is a BYOK request,
      so no platform credits apply. An attached credential that cannot be
      resolved fails loudly instead of falling back to the platform key.
      `for_listing` marks an admin listing a provider's models, which may use a
      tenant credential that no enabled provider uses yet. `model` and
      `capability` bind a model-call token to the requested provider/model/
      capability so a tenant credential is only reachable for an enabled model.
    - No credential name (null / empty / whitespace): return the platform
      credentials, so platform credit tracking applies. A platform-level vault
      credential for the provider wins; otherwise the credentials from settings.

    Returns a `CredentialResolution` carrying the provider-aware kwargs and a
    flag indicating whether platform (env) credentials are in use. This is the
    single source of truth for authentication and billing across text
    generation, streaming, STT and TTS.
    """
    if not is_byok(credential_name):
        return CredentialResolution(kwargs=_platform_kwargs(provider, user), uses_platform_credentials=True)

    credential_name = str(credential_name).strip()
    vault_credential = VaultCredentialManager()
    credential = vault_credential.get_vault_credential_secret_by_name(
        credential=credential_name,
        jwt=user.access_token,
        env_type=user.env_type,
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
        space_id=user.space_id,
        model_call=True,
        list_models=for_listing,
        provider=None if for_listing else provider,
        model=None if for_listing else model,
        capability=None if for_listing else capability,
    )
    if not credential:
        logger.error(f"[LLM-V2] Invalid BYOK credentials for provider {provider}")
        raise HTTPException(status_code=400, detail="No valid credentials found.")

    credential_data = credential.get("data") or credential
    # The vault credential secret carries a display Name at the top level; fall back to the
    # credential name when it is not present so BYOK usage can still be attributed.
    resolved_name = credential.get("Name") or credential_data.get("Name") or credential_name

    return CredentialResolution(
        kwargs=_credential_kwargs(provider, credential_data),
        uses_platform_credentials=False,
        credential_name=resolved_name,
    )


def _credential_kwargs(provider: str, credential_data: dict) -> dict:
    """Map a decrypted vault credential payload to provider-aware LiteLLM kwargs."""
    if provider in _AWS_PROVIDERS:
        kwargs: dict = {
            "aws_access_key_id": credential_data.get("AccessKeyId"),
            "aws_secret_access_key": credential_data.get("SecretAccessKey"),
            "aws_region_name": credential_data.get("Region"),
        }
        session_token = credential_data.get("SessionToken")
        if session_token:
            kwargs["aws_session_token"] = session_token
    elif provider in _VERTEX_PROVIDERS:
        kwargs = {
            "vertex_project": credential_data.get("ProjectId"),
            "vertex_location": credential_data.get("Location"),
            "vertex_credentials": credential_data.get("ServiceAccountJson"),
        }
    elif provider in _AZURE_PROVIDERS:
        kwargs = {
            "api_key": credential_data.get("ApiKey"),
            "api_base": credential_data.get("Endpoint") or credential_data.get("Url"),
            "api_version": credential_data.get("ApiVersion"),
        }
    elif provider in _WATSONX_PROVIDERS:
        kwargs = {
            "api_key": credential_data.get("ApiKey"),
            "watsonx_project_id": credential_data.get("ProjectId"),
            "watsonx_region": credential_data.get("Region"),
        }
    else:
        kwargs = {
            "api_key": credential_data.get("ApiKey"),
            "api_base": _normalize_api_base(provider, credential_data.get("Url") or credential_data.get("Host")),
            "api_version": credential_data.get("ApiVersion"),
        }
    return {k: v for k, v in kwargs.items() if v is not None}


def resolve_credential_name(
    credential_name: str | None,
    user: User | None = None,
    *,
    jwt: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    capability: str | None = None,
) -> str | None:
    """Resolve the display name for a vault credential name.

    Used for BYOK usage attribution. Returns the credential's `Name` if the
    secret is found, otherwise falls back to the credential name itself.
    Accepts either a `User` instance (from which the access token and tenant
    scoping are read) or a raw `jwt` keyword argument. `provider`, `model` and
    `capability` bind the lookup to the same model call that resolved it.
    """
    if not is_byok(credential_name):
        return None

    credential_name = str(credential_name).strip()
    access_token = jwt
    tenant_id = None
    space_id = None
    env_type = "dev"
    if access_token is None and user is not None:
        access_token = user.access_token
        tenant_id = str(user.tenant_id) if getattr(user, "tenant_id", None) else None
        space_id = getattr(user, "space_id", None)
        env_type = getattr(user, "env_type", "dev")

    if not access_token:
        logger.warning(
            f"[LLM-V2] resolve_credential_name called without an access token for credential {credential_name}"
        )
        return credential_name

    try:
        vault_credential = VaultCredentialManager()
        credential = vault_credential.get_vault_credential_secret_by_name(
            credential=credential_name,
            jwt=access_token,
            env_type=env_type,
            tenant_id=tenant_id,
            space_id=space_id,
            model_call=True,
            provider=provider,
            model=model,
            capability=capability,
        )
        if not credential:
            return credential_name

        credential_data = credential.get("data") or credential
        name = credential.get("Name") or credential_data.get("Name")
        return name if name else credential_name
    except Exception as exc:
        logger.warning(
            f"[LLM-V2] Failed to resolve credential name for {credential_name}: {exc}"
        )
        return credential_name


def is_byok(credential_name: str | None) -> bool:
    """True when the caller supplied their own (BYOK) credentials.

    A null, empty, or whitespace-only credential name counts as no credential,
    so the request runs on the platform credentials.
    """
    if not credential_name:
        return False
    cleaned = str(credential_name).strip()
    return cleaned != ""


def _platform_kwargs(provider: str, user: User | None) -> dict:
    """Platform vault credential kwargs for the provider, else the settings credentials."""
    credential_data = _platform_vault_credential_data(provider, user)
    if credential_data:
        kwargs = {k: v for k, v in _credential_kwargs(provider.lower(), credential_data).items() if v != ""}
        if _has_secret(provider.lower(), kwargs):
            return kwargs
    return _platform_credentials_kwargs(provider)


def resolve_platform_api_credentials(provider: str, user: User | None) -> tuple[str | None, str | None]:
    """Platform api key and base URL for a key-based provider: the platform vault credential, else settings."""
    provider = provider.lower()
    credential_data = _platform_vault_credential_data(provider, user)
    if credential_data and credential_data.get("ApiKey"):
        return credential_data["ApiKey"], credential_data.get("Url") or credential_data.get("Host") or _settings_api_url(provider)
    return _settings_api_key(provider), _settings_api_url(provider)


def _platform_vault_credential_data(provider: str, user: User | None) -> dict | None:
    access_token = getattr(user, "access_token", None)
    if not access_token:
        return None
    credential = VaultCredentialManager().get_platform_model_credential(
        provider=provider.lower(),
        jwt=access_token,
        env_type=getattr(user, "env_type", "dev"),
        tenant_id=str(user.tenant_id) if getattr(user, "tenant_id", None) else None,
        space_id=getattr(user, "space_id", None),
    )
    if not credential:
        return None
    return credential.get("data") or credential


def _has_secret(provider: str, kwargs: dict) -> bool:
    if provider in _AWS_PROVIDERS:
        return bool(kwargs.get("aws_secret_access_key"))
    if provider in _VERTEX_PROVIDERS:
        return bool(kwargs.get("vertex_credentials"))
    return bool(kwargs.get("api_key"))


def _settings_api_key(provider: str) -> str | None:
    return {
        "openai": settings.OPENAI_API_KEY,
        "anthropic": settings.CLAUDE_API_KEY,
        "gemini": settings.GEMINI_API_KEY,
        "openrouter": settings.OPENROUTER_API_KEY,
    }.get(provider)


def _settings_api_url(provider: str) -> str | None:
    return {
        "openai": settings.OPENAI_API_URL,
        "anthropic": settings.CLAUDE_API_URL,
        "gemini": settings.GEMINI_API_URL,
        "openrouter": settings.OPENROUTER_API_URL,
    }.get(provider)


def _platform_credentials_kwargs(provider: str) -> dict:
    """Build LiteLLM kwargs from platform settings for the given provider.

    pydantic_settings loads .env/.env.local into `settings` but does not export
    them back into os.environ. LiteLLM reads API keys from os.environ, so we
    must pass the platform credentials explicitly for non-BYOK requests.
    """
    provider = provider.lower()

    if provider == "openai":
        return _drop_empty(
            api_key=settings.OPENAI_API_KEY,
            api_base=settings.OPENAI_API_URL,
        )

    if provider == "anthropic":
        return _drop_empty(
            api_key=settings.CLAUDE_API_KEY,
            api_base=_normalize_api_base(provider, settings.CLAUDE_API_URL),
        )

    if provider == "gemini":
        return _drop_empty(
            api_key=settings.GEMINI_API_KEY,
            api_base=settings.GEMINI_API_URL,
        )

    if provider == "openrouter":
        return _drop_empty(
            api_key=settings.OPENROUTER_API_KEY,
            api_base=settings.OPENROUTER_API_URL,
        )

    if provider == "deepinfra":
        return _drop_empty(
            api_key=settings.DEEPINFRA_API_KEY,
            api_base=settings.DEEPINFRA_API_URL,
        )

    if provider == "ollama":
        return _drop_empty(
            api_base=settings.OLLAMA_API_URL,
            api_key=settings.OLLAMA_API_KEY or None,
        )

    if provider == "elevenlabs":
        return _drop_empty(
            api_key=settings.ELEVENLABS_API_KEY,
            api_base=settings.ELEVENLABS_API_URL,
        )

    # Unknown / unsupported provider: fall back to environment variables so we
    # don't break providers that rely on process-level env configuration.
    return {}


def _normalize_api_base(provider: str, api_base: str | None) -> str | None:
    """Adapt a platform-style base URL to what LiteLLM expects for the provider.

    Platform credentials store Anthropic's URL as 'https://api.anthropic.com/v1'
    (the legacy route appends '/messages'), while LiteLLM appends '/v1/messages'
    to any base that does not already end with it, producing '/v1/v1/messages'.
    """
    if not api_base:
        return api_base
    base = api_base.strip().rstrip("/")
    if provider.lower() == "anthropic":
        if base.endswith("/v1/messages"):
            return base
        if base.endswith("/v1"):
            return base[: -len("/v1")]
    return base


def _drop_empty(**kwargs) -> dict:
    """Return a dict with only truthy values, filtering out empty strings."""
    return {k: v for k, v in kwargs.items() if v}


# Providers that authenticate via AWS credentials.
_AWS_PROVIDERS = {
    "bedrock", "bedrock_mantle", "sagemaker", "sagemaker_chat", "sagemaker_nova",
    "aws_polly", "amazon_nova",
}

# Providers that use Google Vertex service-account credentials.
_VERTEX_PROVIDERS = {"vertex_ai", "vertex_ai_beta"}

# Providers that use Azure OpenAI-style credentials.
_AZURE_PROVIDERS = {"azure", "azure_ai", "azure_text", "azure_anthropic"}

# Providers that use IBM WatsonX credentials.
_WATSONX_PROVIDERS = {"watsonx", "watsonx_text"}
