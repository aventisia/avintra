from fastapi import HTTPException
from langchain_openai import ChatOpenAI

from app.core.config import settings
from app.core.http_clients import async_httpx_client
from app.core.logger import logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.langgraph.providers.anthropic_provider import HOME_CHAT_ACTION
from app.features.langgraph.providers.model_families import (
    bare_model_id,
    xai_supports_effort,
)
from app.features.langgraph.providers.web_search import web_search_enabled
from app.features.litellm.core.credentials import is_byok
from app.features.llm_providers.llm_providers_schemas import LLMRequest

XAI_HOME_CHAT_EFFORTS = ("low", "medium", "high")


def _xai_effort(llm_request: LLMRequest) -> str | None:
    if not (
        getattr(llm_request, "action", None) == HOME_CHAT_ACTION
        or llm_request.is_voice_agent
    ):
        return None
    effort = (llm_request.reasoning_effort or "").strip().lower()
    if effort not in XAI_HOME_CHAT_EFFORTS or not xai_supports_effort(llm_request.model):
        return None
    # IMPORTANT NOTE: xAI documents only none, low and medium for Grok 4.3.
    if effort == "high" and bare_model_id(llm_request.model).startswith("grok-4.3"):
        return "medium"
    return effort


def create_xai_model(
    llm_request: LLMRequest,
    user: User,
) -> ChatOpenAI:
    """
    Create an xAI Grok chat model on the workspace's own xAI credential.
    """
    if not is_byok(llm_request.credential_name):
        raise HTTPException(
            status_code=400,
            detail="xAI models require a workspace xAI API key.",
        )

    vault_credential_manager = VaultCredentialManager()
    logger.debug(
        "Fetching xAI BYOK credentials. credential_name=%s",
        llm_request.credential_name,
    )
    credential = vault_credential_manager.get_vault_credential_secret_by_name(
        credential=llm_request.credential_name,
        jwt=user.access_token,
        env_type=user.env_type,
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
        space_id=user.space_id,
        model_call=True,
        provider="xai",
        model=llm_request.model,
        capability="text",
    )
    if not credential:
        logger.error(
            "xAI BYOK credentials not found. credential_name=%s",
            llm_request.credential_name,
        )
        raise HTTPException(
            status_code=400,
            detail="Unable to retrieve xAI credentials.",
        )

    credential_data = credential.get("data", {})
    resolved_api_key = credential_data.get("ApiKey")
    if not resolved_api_key:
        logger.error("xAI API key missing in BYOK credentials.")
        raise HTTPException(
            status_code=400,
            detail="xAI API key is missing.",
        )

    effort = _xai_effort(llm_request)
    responses_api = web_search_enabled(llm_request)
    model = ChatOpenAI(
        model=llm_request.model,
        max_tokens=llm_request.max_output_tokens,
        stream_usage=True,
        api_key=resolved_api_key,
        base_url=settings.XAI_API_URL,
        http_async_client=async_httpx_client(),
        extra_body={"reasoning_effort": effort} if effort and not responses_api else None,
        # IMPORTANT NOTE: the Responses API takes reasoning.effort, not top-level reasoning_effort.
        reasoning={"effort": effort} if effort and responses_api else None,
        use_responses_api=True if responses_api else None,
        include=["no_inline_citations"] if responses_api else None,
    )
    # IMPORTANT NOTE: the library reads OPENAI_ORG_ID and OPENAI_PROJECT_ID from the environment; never send the platform's to a customer URL.
    for client in (model.root_client, model.root_async_client):
        client.organization = None
        client.project = None
    return model
