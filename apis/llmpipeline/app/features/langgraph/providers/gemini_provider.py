from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core.config import settings
from app.core.credit_manager import CreditManagerService
from app.core.logger import logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.langgraph.providers.anthropic_provider import HOME_CHAT_ACTION
from app.features.langgraph.providers.model_families import (
    gemini_supports_thinking,
    gemini_version,
)
from app.features.litellm.core.credentials import is_byok, resolve_platform_api_credentials
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.litellm.core.provider_registry import strip_catalog_prefix


def normalize_gemini_model_id(model: str) -> str:
    """Return the bare Gemini API model ID for a catalog or API model ID."""

    return strip_catalog_prefix(model, "gemini")


def _to_genai_endpoint(base_url: str | None) -> str | None:
    """
    Reduce a REST base URL to the ``scheme://host[:port]`` base URL google-genai expects.

    ``settings.GEMINI_API_URL`` and vault credentials include the ``/v1beta`` path while the SDK
    appends the API version itself, so keep only the origin. The SDK also requires a scheme for
    HTTP requests, defaulting to https when the configured URL omits it.
    """

    if not base_url:
        return None

    parsed = urlparse(base_url if "://" in base_url else f"//{base_url}")
    host = parsed.hostname or parsed.path
    if not host:
        return None

    netloc = f"{host}:{parsed.port}" if parsed.port else host
    return f"{parsed.scheme or 'https'}://{netloc}"


GEMINI_THINKING_LEVELS = {"low": "low", "medium": "medium", "high": "high"}
GEMINI_THINKING_BUDGETS = {"low": 1024, "medium": 8192, "high": 24576}


def gemini_thinking_kwargs(model: str, reasoning_effort: str | None) -> dict[str, Any]:
    """ChatGoogleGenerativeAI arguments for the requested effort, or none when the model can't take it.

    Gemini 3+ uses ``thinking_level``; Gemini 2.5 thinking models use the equivalent numeric
    ``thinking_budget``.
    """
    effort = (reasoning_effort or "").strip().lower()
    if effort not in GEMINI_THINKING_LEVELS or not gemini_supports_thinking(model):
        return {}
    version = gemini_version(model)
    if version is not None and version[0] >= 3:
        return {"thinking_level": GEMINI_THINKING_LEVELS[effort]}
    return {"thinking_budget": GEMINI_THINKING_BUDGETS[effort]}


def create_gemini_model(
    llm_request: LLMRequest,
    user: User,
    *,
    apply_reasoning_effort: bool = False,
) -> ChatGoogleGenerativeAI:
    """
    Create Gemini chat model using BYOK or platform credentials.
    """

    # Resolved credentials used to create the model
    resolved_api_key: str | None = None
    resolved_base_url: str | None = None

    # Use user-provided credentials when BYOK is enabled
    if is_byok(llm_request.credential_name):

        # Initialize vault credential client
        vault_credential_manager = VaultCredentialManager()

        logger.debug(
            "Fetching Gemini BYOK credentials. credential_name=%s",
            llm_request.credential_name,
        )

        # Retrieve credentials from the vault credential
        credential = vault_credential_manager.get_vault_credential_secret_by_name(
            credential=llm_request.credential_name,
            jwt=user.access_token,
            env_type=user.env_type,
            tenant_id=str(user.tenant_id) if user.tenant_id else None,
            space_id=user.space_id,
            model_call=True,
            provider="gemini",
            model=llm_request.model,
            capability="text",
        )

        # Validate credential exists
        if not credential:
            logger.error(
                "Gemini BYOK credentials not found. credential_name=%s",
                llm_request.credential_name,
            )

            raise HTTPException(
                status_code=400,
                detail="Unable to retrieve Gemini credentials.",
            )

        # Extract credential values
        credential_data = credential.get("data", {})

        # Resolve user API credentials
        resolved_api_key = credential_data.get("ApiKey")
        resolved_base_url = (
            credential_data.get("Url")
            or settings.GEMINI_API_URL
        )

        # Validate API key exists
        if not resolved_api_key:
            logger.error(
                "Gemini API key missing in BYOK credentials."
            )

            raise HTTPException(
                status_code=400,
                detail="Gemini API key is missing.",
            )

        logger.debug(
            "Gemini BYOK credentials loaded successfully."
        )

    else:

        # Initialize credit manager
        credit_manager = CreditManagerService()

        # Validate user credits before using platform resources
        has_credit = credit_manager.has_sufficient_credits(
            task="gemini",
            jwt=user.access_token,
        )

        # Stop request when credits are insufficient
        if not has_credit:
            logger.warning(
                "Insufficient Gemini credits. user=%s",
                user.username,
            )

            raise HTTPException(
                status_code=400,
                detail="Insufficient credits to continue.",
            )

        # Load platform credentials
        resolved_api_key, resolved_base_url = resolve_platform_api_credentials("gemini", user)

        # Validate platform configuration
        if not resolved_api_key or not resolved_base_url:
            logger.error(
                "Gemini platform configuration is missing."
            )

            raise HTTPException(
                status_code=500,
                detail="Gemini configuration is incomplete.",
            )

    # Create Gemini model client.
    # Tool binding and structured output are applied later inside LangGraph nodes.
    chat_model = ChatGoogleGenerativeAI(
        model=normalize_gemini_model_id(llm_request.model),
        max_tokens=llm_request.max_output_tokens,
        api_key=resolved_api_key,
        base_url=_to_genai_endpoint(resolved_base_url),
        **gemini_thinking_kwargs(
            llm_request.model,
            llm_request.reasoning_effort
            if getattr(llm_request, "action", None) == HOME_CHAT_ACTION
            or llm_request.is_voice_agent
            or apply_reasoning_effort
            else None,
        ),
    )
    # IMPORTANT NOTE: the SDK assigns a default sampling value when none is passed, so clear it here to send nothing.
    chat_model.temperature = None
    return chat_model