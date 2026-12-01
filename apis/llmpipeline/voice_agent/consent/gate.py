"""Conversational gate that asks for consent before anything is stored."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from .service import ConsentOutcome, VoiceConsentService
from .state import PURPOSE_AUDIO

# IMPORTANT NOTE: these four script strings are audited. A change here changes
# what a caller is asked, so it needs a compliance review, and the worker must
# deliver them verbatim (never paraphrased by a realtime model).
RECORDING_REQUEST = "May I record this call? Please respond with yes or no."

REASK = "Sorry, I didn't catch that. Please say yes or no."

RECORDING_ON = "Recording is on."
RECORDING_OFF = "Okay, this call won't be recorded."


class ConsentGate:
    """Own the consent turn until every purpose is resolved."""

    def __init__(
        self,
        service: VoiceConsentService,
        *,
        introduction: str | None = None,
    ) -> None:
        self._service = service
        self._introduction = introduction
        self._introduction_spoken = False
        self.on_resolved: Callable[[], Awaitable[set[str]]] | None = None

    @property
    def service(self) -> VoiceConsentService:
        return self._service

    @property
    def reask_text(self) -> str:
        return REASK

    @property
    def awaiting(self) -> bool:
        return self._service.awaiting

    @property
    def disclosure(self) -> str:
        return RECORDING_REQUEST

    async def handle_turn(self, transcript: str) -> str | None:
        """Return the reply text when the gate owns this turn, else ``None``."""

        outcome = await self._service.decide(transcript)
        if outcome is None:
            return None
        if self.on_resolved is not None:
            active = await self.on_resolved()
            if PURPOSE_AUDIO in outcome.granted and PURPOSE_AUDIO not in active:
                outcome.granted.remove(PURPOSE_AUDIO)
                outcome.declined.append(PURPOSE_AUDIO)
        return self.reply_for(outcome)

    def reply_for(self, outcome: ConsentOutcome) -> str:
        parts: list[str] = []
        if PURPOSE_AUDIO in outcome.granted:
            parts.append(RECORDING_ON)
        elif PURPOSE_AUDIO in outcome.declined or PURPOSE_AUDIO in outcome.expired:
            parts.append(RECORDING_OFF)
        if outcome.reask:
            parts.append(REASK)
        if not parts:
            parts.append(REASK)

        if not outcome.reask and self._introduction and not self._introduction_spoken:
            self._introduction_spoken = True
            parts.append(self._introduction)
        return " ".join(parts)
