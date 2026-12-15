"""Escalation through Twilio Programmable Voice and the media gateway.

Twilio places one human leg for either destination type. The gateway joins the
caller's LiveKit room as ``human-{transferId}`` once the human accepts, so a
successful transfer is the arrival of that participant, not a Twilio SDK task.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from app.core.logger import logger

from .models import Destination, TransferOutcome
from .telephony_client import TelephonyClient

if TYPE_CHECKING:
    from ..session_runtime import VoiceSession

HUMAN_IDENTITY = "human"
# IMPORTANT NOTE: the budget must cover Twilio ringing the human (30 s), the spoken
# briefing, and the 15 s accept gather; the worker cannot see those phases, so a
# shorter wait cancelled a leg the human had already accepted.
HUMAN_LEG_TIMEOUT_SECONDS = 90
PHONE = "phone"
SIP = "sip"


def _human_identity(transfer_id: str | None) -> str:
    """The LiveKit identity the gateway publishes for this one attempt."""

    normalized = (transfer_id or "").strip()
    return f"{HUMAN_IDENTITY}-{normalized}" if normalized else HUMAN_IDENTITY


class TwilioTransferHandler:
    """Dials the human through Twilio and waits for the media gateway to join."""

    def __init__(self, session: VoiceSession) -> None:
        self._session = session
        self._client = TelephonyClient(session.claims)
        self._call_sid: str | None = None
        self._human_identity = HUMAN_IDENTITY

    async def transfer(
        self,
        rule_id: str,
        destination: Destination,
        summary: str,
    ) -> TransferOutcome:
        if not destination.target:
            code = "sip_not_configured" if destination.type == SIP else "destination_missing"
            return TransferOutcome(False, code, destination.type)

        self._set_caller_audio_enabled(False)
        try:
            start = await self._client.start(
                rule_id=rule_id,
                destination_type=destination.type,
                destination=destination.target,
                dtmf=destination.dtmf,
                summary=summary,
                caller_identity=self._session.caller_identity,
            )
        except Exception:
            logger.exception(
                "[voice-agent] escalation transfer failed conversation=%s",
                self._session.claims.conversation_id,
            )
            self._set_caller_audio_enabled(True)
            return TransferOutcome(False, _rejected_code(destination.type), destination.type)

        if start.code != "dialing":
            self._set_caller_audio_enabled(True)
            return TransferOutcome(False, start.code, destination.type)

        if not start.call_sid:
            # IMPORTANT NOTE: a dialing response without a SID can never be
            # watched or cancelled, so fail now instead of waiting out the leg.
            self._set_caller_audio_enabled(True)
            return TransferOutcome(False, _rejected_code(destination.type), destination.type)

        self._call_sid = start.call_sid
        self._human_identity = _human_identity(start.transfer_id)
        try:
            connected = await self._wait_for_human()
        except asyncio.CancelledError:
            await self.cancel_pending()
            self._set_caller_audio_enabled(True)
            raise

        if connected:
            return TransferOutcome(True, "connected", destination.type)

        await self.cancel_pending()
        self._set_caller_audio_enabled(True)
        return TransferOutcome(False, "timeout", destination.type)

    async def cancel_pending(self) -> None:
        """Hang up a human leg that never reached the caller room."""

        call_sid = self._call_sid
        self._call_sid = None
        if call_sid:
            await self._client.cancel(call_sid)

    @property
    def human_identity(self) -> str:
        """The identity the gateway publishes for the connected human, if any."""

        return self._human_identity

    async def _wait_for_human(self) -> bool:
        room = self._session.ctx.room
        joined = asyncio.Event()

        def _on_participant_connected(participant) -> None:
            if participant.identity == self._human_identity:
                joined.set()

        # IMPORTANT NOTE: subscribe before the existing-participant check, or a
        # human that joins between the two would wait out the full timeout.
        room.on("participant_connected", _on_participant_connected)
        try:
            if any(
                participant.identity == self._human_identity
                for participant in room.remote_participants.values()
            ):
                return True

            await asyncio.wait_for(joined.wait(), timeout=HUMAN_LEG_TIMEOUT_SECONDS)
            return True
        except TimeoutError:
            return False
        finally:
            room.off("participant_connected", _on_participant_connected)

    def _set_caller_audio_enabled(self, enabled: bool) -> None:
        agent_session = self._session.agent_session
        if agent_session is None:
            return
        try:
            agent_session.input.set_audio_enabled(enabled)
        except RuntimeError:
            return

    def set_caller_audio_enabled(self, enabled: bool) -> None:
        """Re-enable the caller's microphone after the human leg ends."""

        self._set_caller_audio_enabled(enabled)


def _rejected_code(destination_type: str) -> str:
    return "sip_rejected" if destination_type == SIP else "twilio_rejected"
