from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException

from app.core.config import is_community_deployment, settings, workspace_api_url
from app.core.logger import logger
from app.dependencies.authorize import authorize
from app.features.auth.authenticated_user import User
from app.features.langgraph.providers.anthropic_provider import HOME_CHAT_ACTION
from app.features.langgraph.tools.sandbox.automation_ee import run_saved_automation, workspace_headers
from app.features.llm_providers.llm_providers_schemas import LLMRequest

router = APIRouter()


def _available() -> bool:
    return bool(settings.SANDBOX_ENABLED and not is_community_deployment())


@router.get("/automations/availability", dependencies=[Depends(authorize())])
async def get_automation_availability_route():
    return {"available": _available()}


async def _run_context(user: User, automation_id: UUID) -> dict:
    """The stored script and the caller's own connectors, resolved now; only the owner gets them."""

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0), verify=settings.SSL_VERIFY) as client:
            response = await client.get(
                f"{workspace_api_url()}/assist/chat-automations/{automation_id}/run-context",
                headers=workspace_headers(user),
            )
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail="The automation could not be loaded.") from error
    if response.status_code >= 400:
        logger.warning("automation run context refused: %s", response.status_code)
        raise HTTPException(status_code=404, detail="Automation not found.")
    return response.json()["data"]


@router.post("/automations/{automation_id}/run")
async def run_automation_route(automation_id: UUID, user: User = Depends(authorize())):
    if not _available():
        raise HTTPException(status_code=403, detail="Automations are not available.")
    context = await _run_context(user, automation_id)
    request = LLMRequest(
        provider="openai",
        model="none",
        input="",
        action=HOME_CHAT_ACTION,
        conversation_id=context["conversationId"],
        tool_config=context["connectors"],
    )
    return await run_saved_automation(request, user, context["definition"])
