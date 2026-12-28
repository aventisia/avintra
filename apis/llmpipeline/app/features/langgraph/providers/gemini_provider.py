import re
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core.config import settings
from app.core.credit_manager import CreditManagerService
from app.core.logger import logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import is_byok, resolve_platform_api_credentials
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.litellm.core.provider_registry import strip_catalog_prefix


def normalize_gemini_model_id(model: str) -> str:
    """Return the bare Gemini API model ID for a catalog or API model ID."""

    return strip_catalog_prefix(model, "gemini")


def _to_genai_endpoint(base_url: str | None) -> str | None:
    """
    Reduce a REST base URL to the host[:port] expected by the google-genai client.

    ``ChatGoogleGenerativeAI.base_url`` is a convenience alias for the SDK's
    ``client_options['api_endpoint']``. The default async transport (gRPC) only
    accepts a bare ``host[:port]``; passing a full REST URL (scheme + path, e.g.
    ``https://generativelanguage.googleapis.com/v1beta``) makes the client hang
    indefinitely without raising. ``settings.GEMINI_API_URL`` is such a REST URL,
    so strip the scheme and path before handing it to the SDK.
    """

    if not base_url:
        return None

    parsed = urlparse(base_url if "://" in base_url else f"//{base_url}")
    host = parsed.hostname or parsed.path
    if not host:
        return None

    return f"{host}:{parsed.port}" if parsed.port else host


GEMINI_THINKING_LEVELS = ("low", "high")
_GEMINI_MAJOR_VERSION = re.compile(r"gemini-(\d+)")


def gemini_thinking_kwargs(model: str, reasoning_effort: str | None) -> dict[str, Any]:
    """ChatGoogleGenerativeAI arguments for the requested effort, or none when the model can't take it.

    Gemini 3+ thinks at ``high`` unless told otherwise, and streams no reply text until it stops.
    """
    match = _GEMINI_MAJOR_VERSION.search((model or "").lower())
    if reasoning_effort not in GEMINI_THINKING_LEVELS or match is None or int(match.group(1)) < 3:
        return {}
    return {"thinking_level": reasoning_effort}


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
            if llm_request.is_voice_agent or apply_reasoning_effort
            else None,
        ),
    )
    # IMPORTANT NOTE: the SDK assigns a default sampling value when none is passed, so clear it here to send nothing.
    chat_model.temperature = None
    return chat_model