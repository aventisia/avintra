import hashlib
from uuid import UUID

import httpx
import jwt as pyjwt
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.core.config import is_community_deployment, settings, workspace_api_url
from app.core.logger import logger
from app.dependencies.authorize import authorize
from app.features.auth.authenticated_user import User
from app.features.langgraph.providers.anthropic_provider import HOME_CHAT_ACTION
from app.features.langgraph.tools.sandbox.automation_ee import run_saved_automation, workspace_headers
from app.features.langgraph.tools.sandbox.backend_ee import (
    CodeTooLarge,
    SandboxError,
    SandboxLimitReached,
    SandboxQuotaReached,
    SandboxReplyLost,
    SandboxStillWaiting,
)
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import get_backend
from app.features.llm_providers.llm_providers_schemas import LLMRequest

router = APIRouter()

CODE_RUN_TOKEN_HEADER = "X-Code-Run-Token"
MAX_TIMEOUT_S = 120
CODE_RUN_BUSY_MESSAGE = "The server was busy. Try again later."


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


class CodeRunRequest(BaseModel):
    code: str
    timeout_s: int = 60
    waited_s: float = 0
    inputs_json: str = "{}"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def _signed_by_workspace(token: str, user: User, code: str, inputs_json: str) -> bool:
    """The Workspace API signs each code run of a running automation; a person's own sign-in cannot."""

    base = f"https://{settings.APP_BASE_URL}"
    try:
        claims = pyjwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=["HS512"],
            audience=f"{base}/automation-code-runs",
            issuer=base,
            options={"require": ["exp", "aud", "iss"]},
            leeway=5,
        )
    except pyjwt.InvalidTokenError:
        return False
    return (
        claims.get("uid") == str(user.user_id)
        and claims.get("tid") == str(user.tenant_id)
        and claims.get("code_sha256") == _sha256(code)
        and claims.get("inputs_sha256") == _sha256(inputs_json)
    )


@router.post("/automation-code-runs")
async def run_automation_code_route(
    body: CodeRunRequest,
    user: User = Depends(authorize()),
    token: str = Header("", alias=CODE_RUN_TOKEN_HEADER),
):
    if not _available():
        raise HTTPException(status_code=403, detail="The code sandbox is not available on this server.")
    if not _signed_by_workspace(token, user, body.code, body.inputs_json):
        raise HTTPException(status_code=403, detail="Only a running automation can run code here.")
    try:
        result = await get_backend().run_once(
            str(user.tenant_id),
            str(user.user_id),
            body.code,
            max(1, min(body.timeout_s, MAX_TIMEOUT_S)),
            body.waited_s,
            body.inputs_json,
        )
    except SandboxStillWaiting:
        return {"retry": True}
    except SandboxQuotaReached as exc:
        return _not_run(str(exc), exc)
    except SandboxLimitReached as exc:
        return _not_run(CODE_RUN_BUSY_MESSAGE, exc)
    except CodeTooLarge as exc:
        return _not_run("The code is too large.", exc)
    except SandboxReplyLost as exc:
        logger.warning("automation code run reply lost: %s", exc.__cause__ or exc)
        # IMPORTANT NOTE: a 5xx makes the Workspace API audit the code as possibly run.
        raise HTTPException(status_code=502, detail="The reply of the code sandbox was lost.") from exc
    except SandboxError as exc:
        logger.warning("automation code run failed in the sandbox: %s", type(exc).__name__)
        return _not_run("The code sandbox could not run this code.", exc)
    return {
        "error": None,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
        "oom_killed": result.oom_killed,
        "output_limit_hit": result.output_limit_hit,
        "waited_ms": result.waited_ms,
        "audit_entry": result.audit_entry,
        "result_json": result.result_json,
        "script_error": result.script_error,
    }


def _not_run(message: str, error: SandboxError) -> dict:
    return {"error": message, "audit_entry": getattr(error, "audit_entry", None)}
