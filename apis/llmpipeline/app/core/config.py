import os
import sys
from typing import Literal
from urllib.parse import urlparse
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from dotenv import load_dotenv

# Enforce the supported Python version (3.12.x). The project depends on packages
# (e.g. pydub -> pyaudioop) that are not compatible with Python 3.13+.
# Fail fast with a clear message instead of a confusing import error later.
if sys.version_info.major != 3 or sys.version_info.minor != 12:
    raise RuntimeError(
        f"Unsupported Python version: {sys.version_info.major}.{sys.version_info.minor}."
        " This project requires Python 3.12.x. "
        "Install Python 3.12 and recreate the venv with: "
        "`py -3.12 -m venv venv` (Windows) or `python3.12 -m venv venv` (Linux/macOS)."
    )

# Load environment-specific .env (e.g., .env.local).
# We explicitly seed os.environ so libraries like LiteLLM that read env vars
# directly see the same values pydantic_settings will use. .env.local must
# override .env because it holds the real (untracked) secrets.
env = os.getenv("ENV", "local")
env_files = ['.env']
if env == "local":
    env_files.append(f'.env.{env}')

for env_file in env_files:
    if os.path.isfile(env_file):
        load_dotenv(env_file, override=(env_file != '.env'))

# IMPORTANT NOTE: the OpenAI and Anthropic libraries add these headers to every call, including calls to a tenant's own
# address, where they can replace the tenant's key. Blank them, not unset them: LiteLLM reloads .env and restores a missing one.
for custom_headers_variable in ("OPENAI_CUSTOM_HEADERS", "ANTHROPIC_CUSTOM_HEADERS"):
    os.environ[custom_headers_variable] = ""

PLAINTEXT_SANDBOX_HOSTS = {"localhost", "127.0.0.1", "::1", "sandbox-api"}


def checked_sandbox_api_url(url: str, environment: str) -> str:
    if environment == "local" or not url.strip():
        return url
    parsed = urlparse(url.strip())
    if parsed.scheme == "https" or (parsed.scheme == "http" and parsed.hostname in PLAINTEXT_SANDBOX_HOSTS):
        return url
    raise ValueError(
        "SANDBOX_API_URL must be https:// unless it is this host or the bundled sandbox-api service; "
        "a dedicated sandbox server carries the code sandbox token and every run's code"
    )


class Settings(BaseSettings):
    PROJECT_NAME: str = "LLM Pipeline APIs"
    PROJECT_DESCRIPTION: str = "APIs for managing LLM pipelines"
    PLATFORM_VERSION: str = "0.1.44"
    
    # App base url
    APP_BASE_URL: str

    # Whether to verify TLS certificates when calling internal backends (AccountsAPIs / WorkspaceAPIs).
    # In local/dev environments the backend may use a self-signed cert, so set this to false there.
    SSL_VERIFY: bool = True

    # Internal AccountsAPIs URL used for credit checks and usage postings.
    # Resolution order: ACCOUNTS_API_URL, then ACCOUNTS_API_BASE_URL + "/api" (the
    # backend's shared service URL), then https://{APP_BASE_URL}/accounts/api (the nginx prefix).
    ACCOUNTS_API_URL: str = ""
    ACCOUNTS_API_BASE_URL: str = ""

    # Internal WorkspaceAPIs URL used for cloud-connector execution and voice settings.
    # Resolution order: WORKSPACE_API_URL, then WORKSPACE_API_BASE_URL + "/api",
    # then https://{APP_BASE_URL}/workspace/api (the nginx prefix).
    WORKSPACE_API_URL: str = ""
    WORKSPACE_API_BASE_URL: str = ""

    # PostgreSQL settings
    POSTGRESQL_HOST: str
    POSTGRESQL_PORT: str
    POSTGRESQL_USERNAME: str
    POSTGRESQL_PASSWORD: str
    POSTGRESQL_WORKSPACE_DB_NAME: str = "WorkspaceDb"
    POSTGRESQL_ACCOUNTS_DB_NAME: str = "AccountsDb"
    POSTGRESQL_SSL_MODE: Literal["", "require", "verify-full"] = ""
    
    # JWT Settings
    JWT_SECRET_KEY: str
    
    # LLM Providers api keys (Since for enterprise, these keys are optional as they might use BYOK, we will not enforce them to be present)
    OPENAI_API_KEY: str = ""
    DEEPINFRA_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    CLAUDE_API_KEY: str = ""

    # LLM Providers api urls
    OPENAI_API_URL: str = "https://api.openai.com/v1"
    DEEPINFRA_API_URL: str = "https://api.deepinfra.com/v1/openai/chat/completions"
    GEMINI_API_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    OPENROUTER_API_URL: str = "https://openrouter.ai/api/v1"
    CLAUDE_API_URL: str = "https://api.anthropic.com/v1"
    XAI_API_URL: str = "https://api.x.ai/v1"

    CLAUDE_VERSION: str = "2023-06-01"

    # TODO: Need to adjust later
    OLLAMA_API_URL: str = ""
    OLLAMA_API_KEY: str = ""
    QDRANT_URL: str = ""
    QDRANT_API_KEY: str = ""

    # Knowledge-base retrieval caches the context block per tenant, environment,
    # KB selection and query, so a repeated question skips the embedding call and
    # the vector query. Answers can be stale for at most the TTL; 0 disables it.
    KB_CONTEXT_CACHE_TTL_SECONDS: int = 600
    KB_CONTEXT_CACHE_MAX_ENTRIES: int = 256

    # TTS/STT
    ELEVENLABS_API_URL: str = "https://api.elevenlabs.io/v1"
    ELEVENLABS_API_KEY: str = ""

    # LiveKit voice
    LIVEKIT_WS_URL: str = ""
    LIVEKIT_HTTP_URL: str = ""
    LIVEKIT_API_KEY: str = ""
    LIVEKIT_API_SECRET: str = ""
    LIVEKIT_AGENT_NAME: str = "avintra-voice-agent"

    # Call recording: the Voice Agent worker records the call in-process and
    # uploads the OGG to this Azure Blob Storage account. Unset disables
    # recording while keeping calls usable.
    AZURE_BLOB_STORAGE_CONNECTION_STRING: str = ""

    # Voice consent: the small model that classifies a caller's answer before
    # the call may be recorded. Unset falls back to the agent's LLM, then its
    # redaction model; if all are unavailable, only deterministic yes/no works.
    # The provider, model, and credential are one set; the credential applies
    # only to the platform model.
    VOICE_CONSENT_CLASSIFIER_PROVIDER: str = ""
    VOICE_CONSENT_CLASSIFIER_MODEL: str = ""
    VOICE_CONSENT_CLASSIFIER_CREDENTIAL_NAME: str = ""
    VOICE_CONSENT_CONFIDENCE_THRESHOLD: float = 0.8
    VOICE_CONSENT_MAX_ATTEMPTS: int = 2
    VOICE_CONSENT_TIMEOUT_SECONDS: float = 25.0

    # Voice transcript AI redaction: background batches detect names, addresses,
    # and dates of birth without blocking the call. These are global limits.
    VOICE_PII_BATCH_MAX_MESSAGES: int = 20
    VOICE_PII_BATCH_MAX_CHARS: int = 8000
    VOICE_PII_BATCH_MAX_AGE_SECONDS: float = 30.0
    VOICE_PII_BATCH_POLL_SECONDS: float = 5.0
    VOICE_PII_MAX_ATTEMPTS: int = 3
    VOICE_PII_REQUEST_TIMEOUT_SECONDS: float = 20.0
    VOICE_PII_FLUSH_TIMEOUT_SECONDS: float = 30.0

    # Corsair sidecar configuration
    # URL of the Corsair sidecar (llmpipeline calls this directly for Corsair tools).
    # The sidecar is backend-only and private; no auth header is required.
    CORSAIR_API_BASE_URL: str = ""

    # IMPORTANT NOTE: unset or blank means a Community deployment; must mirror the
    # backend's IsCommunityDeployment predicate.
    ON_PREM_TENANT_ID: str = ""
    ON_PREM_INSTANCE_KEY: str = ""

    SANDBOX_ENABLED: bool = False
    SANDBOX_API_URL: str = "http://sandbox-api:4007"
    SANDBOX_API_TOKEN: str = ""

    @field_validator("POSTGRESQL_SSL_MODE", mode="before")
    @classmethod
    def _normalized_ssl_mode(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("SANDBOX_API_URL")
    @classmethod
    def _sandbox_api_url_is_https(cls, value: str) -> str:
        return checked_sandbox_api_url(value, env)

    model_config = SettingsConfigDict(
        env_file=env_files, # System env vars take precedence over these files
        env_file_encoding='utf-8',
        case_sensitive=True,
        extra='ignore'
    )

settings = Settings()


def _internal_api_url(explicit: str, service_base_url: str, module: str) -> str:
    return (
        explicit.rstrip("/")
        or (service_base_url.rstrip("/") + "/api" if service_base_url.strip() else "")
        or f"https://{settings.APP_BASE_URL}/{module}/api"
    )


def accounts_api_url() -> str:
    """The AccountsAPIs base URL, including the ``/api`` path base."""

    return _internal_api_url(settings.ACCOUNTS_API_URL, settings.ACCOUNTS_API_BASE_URL, "accounts")


def is_community_deployment() -> bool:
    """True when the deployment runs as Community (no on-prem tenant identity configured)."""

    return not (
        settings.ON_PREM_TENANT_ID.strip() and settings.ON_PREM_INSTANCE_KEY.strip()
    )


def workspace_api_url() -> str:
    """The WorkspaceAPIs base URL, including the ``/api`` path base."""

    return _internal_api_url(settings.WORKSPACE_API_URL, settings.WORKSPACE_API_BASE_URL, "workspace")


def livekit_http_url() -> str:
    """The LiveKit HTTP API URL, derived from ``LIVEKIT_WS_URL`` when only that is set."""

    return _livekit_url(
        settings.LIVEKIT_HTTP_URL,
        settings.LIVEKIT_WS_URL,
        {"ws": "http", "wss": "https"},
    )


def livekit_ws_url() -> str:
    """The LiveKit WebSocket URL, derived from ``LIVEKIT_HTTP_URL`` when only that is set."""

    return _livekit_url(
        settings.LIVEKIT_WS_URL,
        settings.LIVEKIT_HTTP_URL,
        {"http": "ws", "https": "wss"},
    )


def livekit_server_ws_url() -> str:
    """The voice worker's registration URL, preferring ``LIVEKIT_HTTP_URL`` so it joins the server hosting the rooms."""

    return _livekit_url(
        settings.LIVEKIT_HTTP_URL,
        settings.LIVEKIT_WS_URL,
        {"http": "ws", "https": "wss"},
    )


def _livekit_url(url: str, fallback: str, scheme_map: dict[str, str]) -> str:
    source = (url or fallback).strip().rstrip("/")
    scheme, separator, rest = source.partition("://")
    if not separator or not rest:
        return ""
    return f"{scheme_map.get(scheme.lower(), scheme)}://{rest}"
