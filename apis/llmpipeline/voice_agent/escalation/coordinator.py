"""Rule selection, destination attempts, and the spoken fallback for one call."""

from __future__ import annotations

import asyncio
import inspect
from typing import TYPE_CHECKING

from app.core.logger import logger

from .models import (
    EscalationRule,
    LastFallbackRequest,
    TransferOutcome,
    parse_settings,
)
from .rules import MAX_TRANSFER_ATTEMPTS, select_rule
from .twilio import HUMAN_IDENTITY, TwilioTransferHandler

if TYPE_CHECKING:
    from ..session_runtime import VoiceSession

WORKING_LINE = "One moment, I'm connecting you with a person."
REPROMPT_MESSAGE = (
    "I'm sorry, I couldn't reach a person right now. How else can I help you?"
)
DEFAULT_FALLBACK_MESSAGE = "I'm sorry, I couldn't connect you right now."
END_MESSAGE = "I'm sorry, I couldn't connect you. Goodbye."
SIMULATED_DELAY_SECONDS = 1.0
SIMULATED_CODE = "simulated"


class TransferCoordinator:
    """Runs one transfer per tool call, primary then fallback destination."""

    def __init__(self, session: VoiceSession) -> None:
        self._session = session
        self.settings = parse_settings(session.agent_settings.get("escalation"))
        self._handler = TwilioTransferHandler(session)
        self._attempts = 0
        self._transferring = False
        self._connected = False
        self._connected_rule: EscalationRule | None = None
        self._suppress_reply = False

    @property
    def active(self) -> bool:
        return self.settings.active

    @property
    def is_transferring(self) -> bool:
        return self._transferring

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def human_identity(self) -> str | None:
        """The identity of the connected human, when a transfer dialed one."""

        identity = getattr(self._handler, "human_identity", None)
        return str(identity) if identity else None

    @property
    def human_transfer_id(self) -> str | None:
        identity = self.human_identity or ""
        prefix = f"{HUMAN_IDENTITY}-"
        if identity.startswith(prefix) and identity[len(prefix) :]:
            return identity[len(prefix) :]
        return None

    @property
    def is_idle(self) -> bool:
        return not self._transferring and not self._connected

    @property
    def suppresses_reply(self) -> bool:
        """Whether the coordinator already spoke this turn's outcome."""

        return self._transferring or self._suppress_reply or self._connected

    def release_reply_suppression(self) -> None:
        """Let the engine speak again on the next caller turn."""

        self._suppress_reply = False

    async def human_left(self) -> bool:
        """End a connected human leg and give the call back to the agent."""

        if not self._connected:
            return False
        self._connected = False
        self._suppress_reply = False
        rule = self._connected_rule
        self._connected_rule = None
        restore_audio = getattr(self._handler, "set_caller_audio_enabled", None)
        if restore_audio is not None:
            restore_audio(True)
        if rule is not None:
            self._session.events.escalation_ended(
                rule.id,
                rule.destination.type,
                label=rule.label,
            )
        return True

    async def transfer(
        self,
        reason: str,
        rule_id: str | None = None,
    ) -> TransferOutcome:
        if not self.active:
            return TransferOutcome(False, "escalation_disabled", "")
        if self._transferring:
            return TransferOutcome(False, "in_progress", "")

        rule = select_rule(
            self.settings,
            rule_id,
            conversation_id=self._session.claims.conversation_id,
        )
        if rule is None:
            return TransferOutcome(False, "destination_missing", "")

        self._transferring = True
        self._suppress_reply = True
        controller = getattr(self._session, "call_controller", None)
        try:
            if controller is not None:
                controller.pause()
            self._session.speak_verbatim(WORKING_LINE)
            if self._session.claims.mode == "test":
                return await self._simulate(rule, reason)
            return await self._attempt(rule, reason)
        finally:
            self._transferring = False
            if controller is not None and not self._connected:
                controller.resume()

    async def aclose(self) -> None:
        """Cancel a human leg that is still ringing when the call ends."""

        if self._connected:
            return
        await self._handler.cancel_pending()

    async def _simulate(
        self,
        rule: EscalationRule,
        reason: str,
    ) -> TransferOutcome:
        self._session.events.escalation_simulated(
            rule.id,
            rule.destination.type,
            label=rule.label,
            fallback_chain=self._fallback_chain(rule),
            reason=reason or None,
        )
        await asyncio.sleep(SIMULATED_DELAY_SECONDS)
        await self._run_spoken_fallback()
        return TransferOutcome(False, SIMULATED_CODE, rule.destination.type)

    async def _attempt(
        self,
        rule: EscalationRule,
        reason: str,
    ) -> TransferOutcome:
        briefing = _briefing(reason, rule)
        destinations = [(rule.destination, False)]
        if rule.fallback is not None:
            destinations.append((rule.fallback, True))

        last = TransferOutcome(False, "escalation_failed", rule.destination.type)
        # IMPORTANT NOTE: the budget is per transfer, so a failed attempt never
        # leaves a later caller request with nothing left to dial.
        self._attempts = 0
        for destination, is_fallback in destinations:
            if self._attempts >= MAX_TRANSFER_ATTEMPTS:
                break
            self._attempts += 1

            self._session.events.escalation_dialing(
                rule.id,
                destination.type,
                label=rule.label,
                fallback=is_fallback,
                reason=reason or None,
            )
            outcome = await self._handler.transfer(
                rule.id,
                destination,
                briefing,
            )
            if outcome.ok:
                self._connected = True
                self._connected_rule = rule
                self._session.events.escalation_connected(
                    rule.id,
                    outcome.destination_type,
                    label=rule.label,
                    fallback=is_fallback,
                    identity=getattr(self._handler, "human_identity", None),
                )
                self._session.enter_passive_mode()
                start_human_leg = getattr(
                    self._session, "start_human_leg_transcript", None
                )
                if callable(start_human_leg):
                    try:
                        started = start_human_leg(
                            transfer_id=self.human_transfer_id,
                            human_identity=self.human_identity,
                        )
                        if inspect.isawaitable(started):
                            await started
                    except Exception:
                        logger.exception(
                            "[voice-agent] human leg transcription failed to start conversation=%s",
                            self._session.claims.conversation_id,
                        )
                return outcome

            if outcome.code == "declined":
                self._session.events.escalation_declined(
                    rule.id,
                    outcome.destination_type,
                    label=rule.label,
                    fallback=is_fallback,
                )
            else:
                self._session.events.escalation_failed(
                    rule.id,
                    outcome.destination_type,
                    label=rule.label,
                    fallback=is_fallback,
                    reason=outcome.code,
                )
            last = outcome

        if self.settings.last_fallback is not None:
            self._suppress_reply = False
            return TransferOutcome(
                False,
                last.code,
                last.destination_type,
                last_fallback=LastFallbackRequest(
                    support_email=self.settings.last_fallback.email,
                    fallback_message=self._spoken_fallback_text(),
                    ends_call=self.settings.fallback == "end",
                ),
            )
        await self._run_spoken_fallback()
        return last

    def _spoken_fallback_text(self) -> str:
        fallback = self.settings.fallback
        if fallback == "end":
            return END_MESSAGE
        if fallback == "message":
            return self.settings.fallback_message or DEFAULT_FALLBACK_MESSAGE
        return REPROMPT_MESSAGE

    async def _run_spoken_fallback(self) -> None:
        text = self._spoken_fallback_text()
        if self.settings.fallback != "end":
            self._session.speak_verbatim(text)
            return
        handle = self._session.speak_verbatim(text)
        if handle is None:
            self._session.mark_closed("task_completed")
            return
        asyncio.create_task(self._close_after_playout(handle))

    async def _close_after_playout(self, handle) -> None:
        try:
            await handle.wait_for_playout()
        finally:
            self._session.mark_closed("task_completed")

    def _fallback_chain(self, rule: EscalationRule) -> list[str]:
        chain = [rule.destination.type]
        if rule.fallback is not None:
            chain.append(rule.fallback.type)
        chain.append(self.settings.fallback)
        return chain


def _briefing(reason: str, rule: EscalationRule) -> str:
    summary = (reason or "").strip() or rule.condition or rule.label
    if not summary:
        logger.info(
            "[voice-agent] escalation rule has no briefing text rule=%s",
            rule.id,
        )
        return "A caller is waiting to speak with you."
    return f"The caller needs help with: {summary}"[:300]
