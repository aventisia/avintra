"""One destination agent's greeting lifecycle after a confirmed handover."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from .handover import AGENT_ROLE_PRIMARY, persona_prompt

ACTIVATION_DIRECTION_FORWARD = "forward"
ACTIVATION_DIRECTION_RETURN = "return"

ACTIVATION_PENDING = "pending"
ACTIVATION_GREETING = "greeting"
ACTIVATION_DONE = "done"
ACTIVATION_FAILED = "failed"

_ACTIVE_STATUSES = (ACTIVATION_PENDING, ACTIVATION_GREETING)


def activation_direction(identity: dict[str, Any]) -> str:
    """Return whether this activation returns to the primary or forwards on."""

    if str(identity.get("role") or "") == AGENT_ROLE_PRIMARY:
        return ACTIVATION_DIRECTION_RETURN
    return ACTIVATION_DIRECTION_FORWARD


def greeting_instruction(settings: dict[str, Any], *, direction: str) -> str:
    """Build the destination-only greeting instruction for one activation."""

    name = str(settings.get("agentName") or "").strip() or "the agent"
    persona = persona_prompt(settings)
    if direction == ACTIVATION_DIRECTION_RETURN:
        opening = (
            "A handover is complete. You are now the primary agent again on this "
            f"call. Your name is {name}. This first turn is a brief greeting only: "
            "welcome the caller back, briefly introduce yourself, and offer to help."
        )
    else:
        opening = (
            "A handover is complete. You are now the active agent on this call. "
            f"Your name is {name}. This first turn is a brief greeting only: greet "
            "the caller, introduce yourself, and offer to help."
        )
    lines = [
        opening,
        "Do not answer the caller's previous request in this turn, do not call "
        "tools, and do not mention the handover, a transfer, or any system event.",
        "Then stop and wait for the caller.",
    ]
    if persona:
        lines.append(f"Speak in your configured persona:\n{persona}")
    return "\n".join(lines)


@dataclass
class AgentActivation:
    """One confirmed switch's greeting, guarded against duplicates and staleness."""

    request_id: str
    direction: str
    identity: dict[str, Any]
    settings: dict[str, Any]
    instruction: str
    id: str = field(default_factory=lambda: uuid4().hex)
    status: str = ACTIVATION_PENDING
    greeting_started: bool = False
    greeting_done: bool = False
    speaking: bool = False
    deferred_transcript: str | None = None
    handle: Any = None
    ready: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def active(self) -> bool:
        return self.status in _ACTIVE_STATUSES

    @property
    def finished(self) -> bool:
        return not self.active

    def mark_started(self) -> bool:
        """Claim the single greeting turn for this activation."""

        if self.greeting_started or not self.active:
            return False
        self.greeting_started = True
        self.status = ACTIVATION_GREETING
        return True

    def mark_finished(self, status: str = ACTIVATION_DONE) -> None:
        self.status = status
        self.greeting_done = status == ACTIVATION_DONE
        self.speaking = False
        self.ready.set()

    def defer_transcript(self, transcript: str) -> None:
        text = " ".join((transcript or "").split())
        if text:
            self.deferred_transcript = text
