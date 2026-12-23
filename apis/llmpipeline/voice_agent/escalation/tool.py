"""The ``transfer_to_human`` tool shared by the pipeline and realtime engines."""

from __future__ import annotations

from typing import TYPE_CHECKING

from langchain_core.tools import BaseTool, StructuredTool
from livekit.agents import ToolResult, function_tool, llm

from .last_fallback import last_fallback_tool_instruction
from .models import TRANSFER_TOOL_NAME, EscalationSettings, TransferOutcome

if TYPE_CHECKING:
    from .coordinator import TransferCoordinator


def pipeline_transfer_tool(coordinator: TransferCoordinator) -> BaseTool:
    """Build the LangGraph tool the pipeline planner can select."""

    description = tool_description(coordinator.settings)

    async def transfer_to_human(
        reason: str,
        rule_id: str | None = None,
    ) -> str:
        outcome = await coordinator.transfer(reason, rule_id)
        return _spoken_result(outcome)

    return StructuredTool.from_function(
        coroutine=transfer_to_human,
        name=TRANSFER_TOOL_NAME,
        description=description,
    )


def realtime_transfer_tool(coordinator: TransferCoordinator) -> llm.Tool:
    """Build the LiveKit function tool for a realtime session."""

    description = tool_description(coordinator.settings)

    @function_tool(name=TRANSFER_TOOL_NAME, description=description)
    async def transfer_to_human(
        reason: str,
        rule_id: str | None = None,
    ) -> ToolResult:
        outcome = await coordinator.transfer(reason, rule_id)
        # IMPORTANT NOTE: the coordinator speaks the handoff and fallback lines
        # itself, so a reply here would talk over the person on the line. A Last
        # Fallback returns control to the model so it can send the support email.
        return ToolResult(
            _spoken_result(outcome),
            reply_required=outcome.last_fallback is not None,
        )

    return transfer_to_human


def tool_description(settings: EscalationSettings) -> str:
    rules = "\n".join(
        f"- id: {rule.id} | {rule.label} ({rule.type}): {rule.condition}"
        for rule in settings.rules
    )
    return (
        "Transfer the caller to a person. Use this only when the caller asks for a "
        "person or their need matches one of the escalation rules below. Pass the "
        "matching rule id and a one-line reason in the caller's own words.\n"
        f"{rules}"
    )


def _spoken_result(outcome: TransferOutcome) -> str:
    if outcome.ok:
        return "Connected."
    if outcome.code == "simulated":
        return "This was only a test, so no one was called."
    if outcome.last_fallback is not None:
        return last_fallback_tool_instruction(outcome.last_fallback)
    return "No transfer could be made; continue helping the caller."
