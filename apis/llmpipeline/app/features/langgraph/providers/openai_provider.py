import json
from typing import Any

from fastapi import HTTPException
from langchain_openai import ChatOpenAI

from app.core.config import settings
from app.core.http_clients import async_httpx_client
from app.core.logger import logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.core.credit_manager import CreditManagerService
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import is_byok, resolve_platform_api_credentials
from app.features.langgraph.providers.web_search import web_search_enabled
from app.features.llm_providers.llm_providers_schemas import LLMRequest

_REASONING_MODEL_PREFIXES = ("o1", "o3", "o4", "gpt-5", "gpt-6")


def _supports_reasoning_effort(model_name: str) -> bool:
    """
    Return True when the model is known to accept ``reasoning_effort``.

    Only OpenAI reasoning families (o-series, gpt-5* and gpt-6*) support the
    parameter. Sending it to any other model (e.g. gpt-4o-mini) makes the
    provider reject the whole request with a 400.
    """

    normalized = (model_name or "").strip().lower().rsplit("/", 1)[-1]

    if "chat" in normalized:
        return False

    return normalized.startswith(_REASONING_MODEL_PREFIXES)


def create_openai_model(
    llm_request: LLMRequest,
    user: User,
) -> ChatOpenAI:
    """
    Create OpenAI chat model using BYOK or platform credentials.
    """

    # Variables resolved from either BYOK or platform configuration
    resolved_api_key: str | None
    resolved_base_url: str | None

    # Use user-provided OpenAI credentials when BYOK is enabled
    if is_byok(llm_request.credential_name):

        # Initialize vault credential client
        vault_credential_manager = VaultCredentialManager()

        logger.debug(
            "Fetching OpenAI BYOK credentials. credential_name=%s",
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
            provider="openai",
            model=llm_request.model,
            capability="text",
        )

        # Validate credential exists
        if not credential:
            raise HTTPException(
                status_code=400,
                detail="Unable to retrieve OpenAI credentials.",
            )

        # Extract credential values
        credential_data = credential.get("data", {})

        # Resolve user API credentials
        resolved_api_key = credential_data.get("ApiKey")
        resolved_base_url = (
            credential_data.get("Url")
            or settings.OPENAI_API_URL
        )

        # Validate API key exists
        if not resolved_api_key:
            raise HTTPException(
                status_code=400,
                detail="OpenAI API key is missing.",
            )

        logger.debug(
            "OpenAI BYOK credentials loaded successfully."
        )

    else:

        # Initialize credit manager
        credit_manager = CreditManagerService()

        # Validate user credits before using platform resources
        has_credit = credit_manager.has_sufficient_credits(
            task="openai",
            jwt=user.access_token,
        )

        # Stop request when credits are insufficient
        if not has_credit:
            logger.warning(
                "Insufficient OpenAI credits. user=%s",
                user.username,
            )

            raise HTTPException(
                status_code=400,
                detail="Insufficient credits to continue.",
            )
        
        # Load platform credentials
        resolved_api_key, resolved_base_url = resolve_platform_api_credentials("openai", user)

        # Validate platform configuration
        if not resolved_api_key or not resolved_base_url:
            raise HTTPException(
                status_code=400,
                detail="OpenAI configuration is incomplete.",
            )

    # Create OpenAI model instance.
    # Tool binding and structured output are applied later inside LangGraph nodes.
    # For reasoning models (o1/o3/o4/gpt-5/gpt-6) we pass `reasoning_effort` (when set)
    # so the model emits reasoning content that can be streamed live. Some
    # providers expect it via `extra_body` rather than as a top-level ChatOpenAI
    # arg, so we set it on extra_body to be safe across OpenAI-compatible
    # endpoints. Non-reasoning models reject the parameter, so it is only
    # forwarded when the model is known to support it.
    effort = (
        llm_request.reasoning_effort
        if _supports_reasoning_effort(llm_request.model)
        else None
    )
    responses_api = web_search_enabled(llm_request)

    model = ChatOpenAI(
        model=llm_request.model,
        max_tokens=llm_request.max_output_tokens,
        stream_usage=True,
        api_key=resolved_api_key,
        base_url=resolved_base_url,
        http_async_client=async_httpx_client(),
        extra_body={"reasoning_effort": effort} if effort and not responses_api else None,
        # IMPORTANT NOTE: the Responses API rejects a top-level `reasoning_effort`; it takes `reasoning.effort`.
        reasoning={"effort": effort} if effort and responses_api else None,
        use_responses_api=True if responses_api else None,
    )
    # IMPORTANT NOTE: the library reads OPENAI_ORG_ID and OPENAI_PROJECT_ID from the environment; never send the platform's to a customer URL.
    for client in (model.root_client, model.root_async_client):
        client.organization = None
        client.project = None
    return model
