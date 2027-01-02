import json
from typing import Any, Literal
from uuid import uuid4
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.config import settings
from app.core.database import get_db_session_context
from app.dependencies.authorize import authorize
from app.features.auth.authenticated_user import User
from app.features.custom_tools.url_guard import UnsafeUrlError
from app.features.llm_providers.llm_providers_schemas import LLMChunkResponse, LLMRequest
from app.features.langgraph.services.automation_build_ee import stream_automation_build
from app.features.langgraph.services.chat_service import chat_service
from app.features.langgraph.services.transcript_webhook_service import (
    deliver_transcript_webhook,
    load_transcript_ready_payload,
    validate_webhook_url,
)
from app.features.llm_providers.llm_kb_retrieval import retrieve_and_inject_kb_context
from app.core.logger import logger


router = APIRouter()


class ApprovalDecision(BaseModel):
    """One user decision for a pending human-approval tool call."""

    tool_call_id: str
    decision: Literal["approve", "deny"]


class ChatApprovalRequest(BaseModel):
    """Resume payload for a chat turn paused on tool approval."""

    conversation_id: str
    decisions: list[ApprovalDecision] = []


class TranscriptWebhookRequest(BaseModel):
    """Request body for one transcript-ready webhook notification."""

    webhook_url: str
    webhook_secret: str | None = None
    ended_at: str | None = None
    agent_identity: dict[str, Any] | None = None
    mode: str | None = None
    idempotency_key: str | None = None


# -----------------------------------------------------------
# Generate Chat Completion (LangGraph)
# -----------------------------------------------------------
# Endpoint Responsibilities:
#   • Normalize incoming request data.
#   • Resolve BYOK credentials.
#   • Retrieve and inject Knowledge Base context.
#   • Execute the LangGraph workflow.
#   • Support both streaming (SSE) and standard responses.
#   • Preserve conversation state using the provided conversation_id.
# -----------------------------------------------------------
@router.post("/chat/completions")
async def generate_langgraph_response_route(
    request: LLMRequest,
    user: User = Depends(authorize()),
):

    logger.debug(
        "Received chat completion request. stream=%s conversation_id=%s model=%s temp=%s",
        request.stream,
        request.conversation_id,
        request.model,
        request.is_temp_chat,
    )

    try:

        # -------------------------------------------------------
        # Normalize Credential Identifier
        # -------------------------------------------------------
        # Normalize Credential Identifier
        # -------------------------------------------------------
        # Convert empty or whitespace-only values to None so downstream services can
        # consistently interpret the request as not using a BYOK credential.
        credential_name = (
            str(request.credential_name).strip()
            if request.credential_name
            else None
        )

        if not credential_name:
            request.credential_name = None
        else:
            request.credential_name = credential_name

        if request.conversation_id is None:
            request.conversation_id = str(uuid4())


        # -------------------------------------------------------
        # Inject Knowledge Base Context
        # -------------------------------------------------------
        # When one or more knowledge bases are configured, retrieve relevant context and enrich the user prompt before the LangGraph workflow begins.
        # -------------------------------------------------------
        if request.kb_names:
            await retrieve_and_inject_kb_context(
                request,
                user,
            )

        # -------------------------------------------------------
        # Streaming Response (Server-Sent Events)
        # -------------------------------------------------------
        # Stream LangGraph events to the client as they become available. Each event is serialized 
        # into JSON and sent using the Server-Sent Events (SSE) protocol.
        # -------------------------------------------------------
        if request.stream:
            async def event_generator():
                async with get_db_session_context(
                    settings.POSTGRESQL_WORKSPACE_DB_NAME,
                ) as session:
                    async for chunk in chat_service.stream(
                        request,
                        user,
                        db_session=session,
                    ):
                        yield _serialize_chunk(chunk)
                        if not request.is_temp_chat:
                            await session.commit()

            return StreamingResponse(
                event_generator(),
                media_type="text/event-stream",
            )

        # -------------------------------------------------------
        # Standard (Non-Streaming) Response
        # -------------------------------------------------------
        # Execute the LangGraph workflow synchronously and return
        # the completed response once generation finishes.
        # -------------------------------------------------------
        if request.is_temp_chat:
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME,
            ) as session:
                response = await chat_service.invoke(
                    request,
                    user,
                    db_session=session,
                )
        else:
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME,
            ) as session:
                response = await chat_service.invoke(
                    request,
                    user,
                    db_session=session,
                )
                await session.commit()

        return response

    except HTTPException:
        logger.warning(
            "Request terminated with HTTPException."
        )
        raise

    except Exception:
        logger.exception(
            "Unexpected error occurred while generating LangGraph response."
        )

        raise HTTPException(
            status_code=400,
            detail="Failed to generate LangGraph response.",
        )


GENERIC_STREAM_ERROR_MESSAGE = "The assistant couldn't finish this reply. Please try again."
CREDENTIAL_STREAM_ERROR_MESSAGE = (
    "The AI model isn't configured for this workspace yet. Ask an admin to check its API key."
)


def _stream_error_message(exc: Exception) -> str:
    if isinstance(exc, HTTPException):
        return CREDENTIAL_STREAM_ERROR_MESSAGE
    if isinstance(exc, ValueError) and str(exc):
        return str(exc)
    return GENERIC_STREAM_ERROR_MESSAGE


@router.post("/chat/completions/normalized")
async def generate_langgraph_response_normalized_route(
    request: LLMRequest,
    user: User = Depends(authorize()),
):
    """Stream a chat completion using the normalized, frontend-friendly protocol.

    Yields clean ``LLMChunkResponse``-shaped SSE frames (``delta``, ``tool_call``,
    ``tools``, ``followup``, ``done``) that the browser chat client can consume
    directly for token streaming, tool calling, and follow-up suggestions.

    Returns:
        A ``text/event-stream`` SSE response.
    """

    credential_name = str(request.credential_name).strip() if request.credential_name else None
    if not credential_name:
        request.credential_name = None
    else:
        request.credential_name = credential_name

    if request.conversation_id is None:
        request.conversation_id = str(uuid4())

    if request.build_key and request.build_blueprint and not request.is_temp_chat:
        return StreamingResponse(
            (_serialize_chunk(chunk) async for chunk in stream_automation_build(request, user)),
            media_type="text/event-stream",
        )

    if request.kb_names:
        await retrieve_and_inject_kb_context(request, user)

    async def event_generator():
        try:
            async with get_db_session_context(settings.POSTGRESQL_WORKSPACE_DB_NAME) as session:
                async for chunk in chat_service.stream_normalized(request, user, db_session=session):
                    yield _serialize_chunk(chunk)
                    if not request.is_temp_chat:
                        await session.commit()
        except Exception as exc:
            # IMPORTANT NOTE: a stream that dies without a frame looks like an empty reply to
            # the client, so the failure is sent as an error frame before the body closes.
            logger.exception("Normalized chat stream failed. conversation_id=%s", request.conversation_id)
            message = _stream_error_message(exc)
            yield _serialize_chunk(
                LLMChunkResponse(
                    provider=request.provider,
                    model=request.model,
                    output=message,
                    type="error",
                    conversation_id=request.conversation_id,
                )
            )

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/chat/completions/approvals")
async def approve_langgraph_tool_calls_route(
    request: ChatApprovalRequest,
    user: User = Depends(authorize()),
):
    """Resume a paused chat turn after the user reviewed pending tool calls.

    Reuses the normalized SSE protocol so the client renders the resumed
    ``tool_call`` results, text deltas, follow-ups, and final ``done`` frame
    exactly like a regular turn. Returns 409 when the conversation has no
    pending approval (never paused, already decided, or expired after a
    restart).
    """

    pending = await chat_service.get_pending_approval(
        request.conversation_id,
        user,
    )
    if pending is None:
        raise HTTPException(
            status_code=409,
            detail=(
                "No pending tool approval was found for this conversation. "
                "It may have expired; please retry the original request."
            ),
        )

    paused_request, pending_calls = pending

    # Decisions must target the calls this pause actually surfaced; a stale or
    # tampered client id is rejected rather than silently ignored.
    pending_ids = {call["tool_call_id"] for call in pending_calls}
    unknown_ids = [
        decision.tool_call_id
        for decision in request.decisions
        if decision.tool_call_id not in pending_ids
    ]
    if unknown_ids:
        raise HTTPException(
            status_code=409,
            detail=(
                "Approval decisions do not match the pending tool calls "
                f"(unknown: {', '.join(unknown_ids)}). The pause may have "
                "changed; please retry the original request."
            ),
        )

    decisions = {
        decision.tool_call_id: decision.decision
        for decision in request.decisions
    }

    async def event_generator():
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME,
        ) as session:
            async for chunk in chat_service.stream_normalized(
                paused_request,
                user,
                db_session=session,
                resume_decisions=decisions,
            ):
                yield _serialize_chunk(chunk)
                if not paused_request.is_temp_chat:
                    await session.commit()

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/chat/conversations/{conversation_id}/transcript-webhook")
async def deliver_transcript_webhook_route(
    conversation_id: str,
    request: TranscriptWebhookRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(authorize()),
):
    """Accept one transcript-ready notification and deliver it after responding.

    The event carries call metadata only, never transcript content. It is signed
    with ``X-Avintra-Signature`` when the flow has a signing secret. Delivery
    runs in the background so the ending call never waits for the receiver;
    failures are logged here. Only an unsafe URL is rejected with a 400.
    """

    try:
        webhook_url = await validate_webhook_url(request.webhook_url)
    except UnsafeUrlError:
        raise HTTPException(
            status_code=400,
            detail="Webhook URL must be an absolute https URL that resolves to a public address.",
        )

    async with get_db_session_context(
        settings.POSTGRESQL_WORKSPACE_DB_NAME,
    ) as session:
        payload = await load_transcript_ready_payload(
            session,
            conversation_id,
            user,
            ended_at=request.ended_at,
            agent_identity=request.agent_identity,
            mode=request.mode,
        )

    if payload is None:
        return {"accepted": False}
    background_tasks.add_task(
        deliver_transcript_webhook,
        webhook_url,
        payload,
        secret=request.webhook_secret,
        idempotency_key=request.idempotency_key,
    )
    return {"accepted": True}


def _serialize_chunk(chunk: Any) -> str:
    """Serialize a stream chunk into a single SSE frame."""

    if isinstance(chunk, BaseModel):
        payload = chunk.model_dump_json()
    elif isinstance(chunk, dict):
        payload = json.dumps(
            chunk,
            default=str,
        )
    elif isinstance(chunk, str):
        payload = chunk
    else:
        payload = json.dumps(
            chunk,
            default=str,
        )

    return f"data: {payload}\n\n"
