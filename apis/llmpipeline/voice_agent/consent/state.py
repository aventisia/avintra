"""Consent state machine for one voice call.

The only consent-gated purpose is ``audio_recording``: chat history is stored
regardless, so recording is the one thing a caller must allow. The initial state
is always ``pending``: nothing in this module can authorize recording on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field

PURPOSE_AUDIO = "audio_recording"
CONSENT_PURPOSES = (PURPOSE_AUDIO,)

PENDING = "pending"
GRANTED = "granted"
DECLINED = "declined"
UNCLEAR = "unclear"
WITHDRAWN = "withdrawn"
EXPIRED = "expired"
GRANT_FAILED = "grant_failed"

METHOD_VOICE = "voice"
METHOD_WAIVER = "waiver"

_TERMINAL = {WITHDRAWN, EXPIRED, GRANT_FAILED}
_RESOLVED = {GRANTED, DECLINED, WITHDRAWN, EXPIRED, GRANT_FAILED}


def transition(current: str, verdict: str) -> str | None:
    """Return the decision a verdict produces, or ``None`` when it is not allowed.

    A negative answer after a grant is a withdrawal, never a second decline.
    Once a purpose is withdrawn or expired it stays that way for the call.
    """

    if current in _TERMINAL:
        return None
    if verdict == WITHDRAWN:
        return WITHDRAWN if current == GRANTED else None
    if verdict == EXPIRED:
        return EXPIRED if current in (PENDING, UNCLEAR) else None
    if current == GRANTED:
        return WITHDRAWN if verdict == DECLINED else None
    if current == DECLINED:
        return GRANTED if verdict == GRANTED else None
    if verdict in (GRANTED, DECLINED, UNCLEAR):
        return verdict
    return None


@dataclass
class PurposeConsent:
    """The state of one consent purpose for the current call."""

    purpose: str
    decision: str = PENDING
    attempts: int = 0
    sequence: int = 0
    method: str = METHOD_VOICE

    @property
    def resolved(self) -> bool:
        return self.decision in _RESOLVED

    @property
    def terminal(self) -> bool:
        return self.decision in _TERMINAL


@dataclass
class ConsentScope:
    """All consent purposes of one call."""

    purposes: dict[str, PurposeConsent] = field(default_factory=dict)

    @classmethod
    def start(
        cls,
        purposes: tuple[str, ...] = CONSENT_PURPOSES,
        *,
        method: str = METHOD_VOICE,
    ) -> "ConsentScope":
        return cls(
            purposes={
                purpose: PurposeConsent(purpose=purpose, method=method)
                for purpose in purposes
            }
        )

    def get(self, purpose: str) -> PurposeConsent | None:
        return self.purposes.get(purpose)

    @property
    def awaiting(self) -> bool:
        return any(
            state.decision in (PENDING, UNCLEAR) for state in self.purposes.values()
        )

    def apply(self, purpose: str, verdict: str) -> str | None:
        state = self.purposes.get(purpose)
        if state is None:
            return None
        next_decision = transition(state.decision, verdict)
        if next_decision is None:
            return None
        state.decision = next_decision
        state.sequence += 1
        if next_decision == UNCLEAR:
            state.attempts += 1
        return next_decision

    def grant_waiver(self) -> None:
        for state in self.purposes.values():
            state.decision = GRANTED
            state.method = METHOD_WAIVER
            state.sequence += 1
