from langchain_core.tools import BaseTool, StructuredTool, tool
from pydantic import BaseModel, Field

from app.features.langgraph.services.handover_confirmation import (
    HANDOVER_ALREADY_PENDING,
    MAX_MANAGER_TARGETS,
    candidate_catalog,
    confirmation_instruction,
    delegate_description,
    fallback_confirmation_question,
    resolve_handover_target,
    text_handover_candidates,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest

VOICE_DELEGATE_TOOL_NAME = "delegate_to_manager"
HANDOVER_CONFIRMATION_REQUIRED = "HANDOVER_CONFIRMATION_REQUIRED"


class DelegateToManagerArgs(BaseModel):
    """Arguments the model passes when it asks to involve another agent."""

    reason: str = Field(description="Why the caller needs the other agent.")
    target_agent_id: str = Field(
        default="",
        description="One of the available agent ids; omit when only one is available.",
    )


@tool(args_schema=DelegateToManagerArgs)
def delegate_to_manager(
    reason: str,
    target_agent_id: str = "",
) -> str:
    """
    Ask the caller for permission to hand over to the configured manager agent.
    Never claim the handover already happened. The caller must answer before
    anything changes; ask the question and wait.
    """

    return (
        f"{HANDOVER_CONFIRMATION_REQUIRED}. No target is available in this "
        "context. Ask the caller for permission before any handover."
    )


def request_handover_candidates(request: LLMRequest) -> list[dict]:
    """Return the active agent's candidates, falling back to the text chain shape."""

    active_id = str((request.agent_metadata or {}).get("id") or "")
    configured = [
        candidate
        for candidate in (request.handover_targets or [])
        if isinstance(candidate, dict) and candidate.get("id")
    ]
    candidates = configured or text_handover_candidates(request.manager_chain)
    return [
        candidate
        for candidate in candidates
        if isinstance(candidate, dict)
        and candidate.get("id")
        and str(candidate.get("id")) != active_id
    ][: MAX_MANAGER_TARGETS + 1]


def build_request_delegate_tool(request: LLMRequest) -> BaseTool:
    """Build the confirmation-only delegate tool for this turn's targets."""

    candidates = request_handover_candidates(request)
    catalog = candidate_catalog(candidates)
    pending = (
        request.handover_pending
        if isinstance(request.handover_pending, dict)
        else None
    )
    requested = {"made": False}

    def invoke(reason: str, target_agent_id: str = "") -> str:
        if pending is not None:
            question = (
                str(pending.get("question") or "").strip()
                or fallback_confirmation_question(pending.get("target") or {})
            )
            return f"{HANDOVER_ALREADY_PENDING} Ask: {question}"
        if requested["made"]:
            return HANDOVER_ALREADY_PENDING

        target = resolve_handover_target(candidates, target_agent_id)
        if target is None:
            if not candidates:
                return (
                    "No agent is available to hand over to. Answer the caller "
                    "yourself."
                )
            return (
                "Unknown target_agent_id. Choose one of: "
                f"{catalog}. Ask the caller again with a valid target."
            )
        requested["made"] = True
        return confirmation_instruction(target)

    return StructuredTool.from_function(
        func=invoke,
        name=VOICE_DELEGATE_TOOL_NAME,
        description=delegate_description(candidates),
        args_schema=DelegateToManagerArgs,
    )
