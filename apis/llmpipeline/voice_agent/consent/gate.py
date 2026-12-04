"""Conversational gate that asks for consent before anything is stored."""

from __future__ import annotations

from collections.abc import Callable

from .service import ConsentOutcome, VoiceConsentService

# IMPORTANT NOTE: these two script strings are audited. A change here changes
# what a caller is asked, so it needs a compliance review, and the worker must
# deliver them verbatim (never paraphrased by a realtime model).
RECORDING_REQUEST = "Would you like to continue this call with recording enabled? Please say yes or no."

REASK = "Sorry, I didn't catch that. Please say yes or no."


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
        self.on_resolved: Callable[[], None] | None = None
        self.on_introduction: Callable[[], None] | None = None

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
    def introduction_pending(self) -> bool:
        return bool(self._introduction and not self._introduction_spoken)

    @property
    def disclosure(self) -> str:
        return RECORDING_REQUEST

    async def handle_turn(self, transcript: str) -> str | None:
        """Return the reply text when the gate owns this turn, else ``None``.

        ``None`` also covers a resolved decision with nothing left to say, so
        callers read ``awaiting`` instead of the reply to learn the state.
        """

        outcome = await self._service.decide(transcript)
        if outcome is None:
            return None
        if outcome.resolved and self.on_resolved is not None:
            # IMPORTANT NOTE: recording startup runs behind the reply; the caller
            # must not wait for it before hearing the opening.
            self.on_resolved()
        return self.reply_for(outcome) or None

    def reply_for(self, outcome: ConsentOutcome) -> str:
        parts: list[str] = []
        if outcome.reask:
            parts.append(REASK)
        if not outcome.reask and self._introduction and not self._introduction_spoken:
            self._introduction_spoken = True
            if self.on_introduction is not None:
                self.on_introduction()
            parts.append(self._introduction)
        return " ".join(parts)
