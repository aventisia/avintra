"""Server-side consent authority for one voice call.

Only this module can produce a ``ConsentGrant``, and the recording module
refuses to start egress without one. The normal chat LLM never touches it.
The decisions are stored in the conversation's consent sidecar blob, so the
caller's refusal survives the call without a new database table.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.core.config import settings
from app.core.logger import logger
from app.features.auth.authenticated_user import User

from .classifier import ConsentClassifier, ConsentVerdict, withdrawal_requested
from .state import (
    DECLINED,
    EXPIRED,
    GRANTED,
    GRANT_FAILED,
    METHOD_VOICE,
    METHOD_WAIVER,
    PENDING,
    PURPOSE_AUDIO,
    UNCLEAR,
    WITHDRAWN,
    ConsentScope,
)

MAX_UTTERANCE_LENGTH = 500


def consent_purposes(agent_settings: dict) -> tuple[str, ...]:
    """Return the purposes this agent must actually store for a call."""

    if not agent_settings.get("callRecording"):
        return ()
    return (PURPOSE_AUDIO,)


def consent_required(agent_settings: dict) -> bool:
    return bool(agent_settings.get("callRecordingConsentRequired", True))


@dataclass(frozen=True)
class ConsentGrant:
    """Capability proving one purpose was granted for this conversation."""

    conversation_id: str
    purpose: str
    method: str


@dataclass
class ConsentOutcome:
    """What the caller's answer did to the consent state."""

    granted: list[str] = field(default_factory=list)
    declined: list[str] = field(default_factory=list)
    expired: list[str] = field(default_factory=list)
    unclear: list[str] = field(default_factory=list)

    @property
    def resolved(self) -> bool:
        return bool(self.granted or self.declined or self.expired)

    @property
    def reask(self) -> bool:
        return bool(self.unclear)


def build_classifier(agent_settings: dict, user: User) -> ConsentClassifier:
    """Prefer the platform classifier settings, falling back to the agent's LLM."""

    llm = agent_settings.get("llm") or {}
    return ConsentClassifier(
        user=user,
        provider=(
            settings.VOICE_CONSENT_CLASSIFIER_PROVIDER.strip()
            or str(llm.get("provider") or "")
        ),
        model=(
            settings.VOICE_CONSENT_CLASSIFIER_MODEL.strip()
            or str(llm.get("model") or "")
        ),
        credential_name=(
            settings.VOICE_CONSENT_CLASSIFIER_CREDENTIAL_NAME.strip()
            or str(llm.get("credentialName") or "")
        ),
    )


class ConsentStore:
    """Persist consent decisions beside the recording so a refusal is provable."""

    def __init__(self, claims) -> None:
        self._claims = claims
        self._purposes: dict[str, dict] = {}

    async def record(
        self,
        *,
        purpose: str,
        decision: str,
        method: str,
        confidence: float | None,
        sequence: int,
        utterance: str | None,
        intent: str | None = None,
        reason: str | None = None,
    ) -> bool:
        # IMPORTANT NOTE: the import is local because recording imports consent;
        # the sidecar helper must not close that cycle at module load.
        from voice_agent.recording_redaction import write_consent_state

        previous = self._purposes.get(purpose)
        self._purposes[purpose] = {
            "decision": decision,
            "method": method,
            "intent": intent,
            "reason": reason,
            "confidence": confidence,
            "sequence": sequence,
            "utterance": (utterance or "")[:MAX_UTTERANCE_LENGTH] or None,
            "updatedAt": datetime.now(UTC).isoformat(),
        }
        written = await asyncio.to_thread(
            write_consent_state, self._claims, dict(self._purposes)
        )
        if not written:
            if previous is None:
                self._purposes.pop(purpose, None)
            else:
                self._purposes[purpose] = previous
            logger.error(
                "[voice-agent] consent persistence failed conversation=%s purpose=%s",
                self._claims.conversation_id,
                purpose,
            )
        return written


class VoiceConsentService:
    """Owns the consent state, the audit rows, and the grants of one call."""

    def __init__(
        self,
        claims,
        agent_settings: dict,
        *,
        user: User,
        classifier: ConsentClassifier | None = None,
        store: ConsentStore | None = None,
        max_attempts: int | None = None,
    ) -> None:
        self._claims = claims
        self._agent_settings = agent_settings
        self._waived = not consent_required(agent_settings)
        self._purposes = consent_purposes(agent_settings)
        self._scope = ConsentScope.start(
            self._purposes, method=METHOD_WAIVER if self._waived else METHOD_VOICE
        )
        self._classifier = classifier or build_classifier(agent_settings, user)
        self._store = store or ConsentStore(claims)
        self._max_attempts = (
            settings.VOICE_CONSENT_MAX_ATTEMPTS if max_attempts is None else max_attempts
        )
        self._grants: dict[str, ConsentGrant] = {}
        self._withdrawal_purposes: list[str] = []

    @property
    def requires_disclosure(self) -> bool:
        return not self._waived and bool(self._purposes)

    @property
    def awaiting(self) -> bool:
        return self._scope.awaiting

    @property
    def purposes(self) -> tuple[str, ...]:
        return self._purposes

    @property
    def audio_granted(self) -> bool:
        state = self._scope.get(PURPOSE_AUDIO)
        return state is not None and state.decision == GRANTED

    def authorize(self, purpose: str) -> ConsentGrant | None:
        return self._grants.get(purpose)

    def decision(self, purpose: str) -> str:
        state = self._scope.get(purpose)
        return state.decision if state is not None else PENDING

    def method(self, purpose: str) -> str:
        state = self._scope.get(purpose)
        return state.method if state is not None else METHOD_VOICE

    async def begin(self) -> None:
        """Resolve the waiver path; otherwise every purpose stays ``pending``."""

        if not self._waived:
            return
        self._scope.grant_waiver()
        for purpose in self._purposes:
            state = self._scope.get(purpose)
            persisted = await self._persist(
                purpose, state, GRANTED, intent="waiver", utterance=None
            )
            if not persisted:
                # IMPORTANT NOTE: without the sidecar the recording download gate
                # cannot see the waiver, so fail closed instead.
                if state is not None:
                    state.decision = DECLINED
                    state.sequence += 1
                continue
            self._grants[purpose] = ConsentGrant(
                conversation_id=self._claims.conversation_id,
                purpose=purpose,
                method=METHOD_WAIVER,
            )

    async def decide(self, transcript: str) -> ConsentOutcome | None:
        """Apply one caller utterance; ``None`` means the turn is not about consent."""

        if not self.awaiting:
            return None

        verdict = await self._classifier.classify(transcript)
        if not verdict.refers_to_recording:
            return None
        return await self._apply(verdict, transcript)

    async def _apply(
        self, verdict: ConsentVerdict, transcript: str
    ) -> ConsentOutcome:
        outcome = ConsentOutcome()

        for purpose in self._purposes:
            state = self._scope.get(purpose)
            if state is None or state.resolved:
                continue

            purpose_verdict = verdict.decision(purpose)
            applied = self._scope.apply(purpose, purpose_verdict.decision)
            if applied is None:
                outcome.unclear.append(purpose)
                continue

            if applied == UNCLEAR:
                if state.attempts >= self._max_attempts:
                    state.decision = EXPIRED
                    state.sequence += 1
                    applied = EXPIRED
                    await self._persist(
                        purpose,
                        state,
                        EXPIRED,
                        intent=verdict.intent,
                        utterance=transcript,
                        confidence=purpose_verdict.confidence,
                    )
                    outcome.expired.append(purpose)
                else:
                    outcome.unclear.append(purpose)
                continue

            if applied == GRANTED:
                persisted = await self._persist(
                    purpose,
                    state,
                    GRANTED,
                    intent=verdict.intent,
                    utterance=transcript,
                    confidence=purpose_verdict.confidence,
                )
                if not persisted:
                    state.decision = UNCLEAR
                    outcome.unclear.append(purpose)
                    continue
                self._grants[purpose] = ConsentGrant(
                    conversation_id=self._claims.conversation_id,
                    purpose=purpose,
                    method=METHOD_VOICE,
                )
                outcome.granted.append(purpose)
                continue

            await self._persist(
                purpose,
                state,
                applied,
                intent=verdict.intent,
                utterance=transcript,
                confidence=purpose_verdict.confidence,
            )
            outcome.declined.append(purpose)

        return outcome

    async def demote(self, purpose: str, reason: str) -> None:
        """Remove a grant whose side effect failed, and record why."""

        state = self._scope.get(purpose)
        if state is None or state.decision != GRANTED:
            return
        # IMPORTANT NOTE: the caller did grant. A failed side effect is a system
        # failure, so it is never recorded as the caller declining.
        state.decision = GRANT_FAILED
        state.sequence += 1
        self._grants.pop(purpose, None)
        await self._persist(purpose, state, GRANT_FAILED, reason=reason)

    def begin_withdrawal(self, transcript: str) -> bool:
        """Mark consent withdrawn synchronously, before egress is stopped."""

        if not self.audio_granted or not withdrawal_requested(transcript):
            return False
        self._withdrawal_purposes = [PURPOSE_AUDIO]
        self._scope.apply(PURPOSE_AUDIO, WITHDRAWN)
        self._grants.pop(PURPOSE_AUDIO, None)
        return True

    async def persist_withdrawal(self, transcript: str) -> None:
        for purpose in self._withdrawal_purposes:
            await self._persist(
                purpose,
                self._scope.get(purpose),
                WITHDRAWN,
                intent="explicit_negative",
                utterance=transcript,
            )

    async def expire_pending(self) -> list[str]:
        """Close any unresolved purpose at the end of the call."""

        expired: list[str] = []
        for purpose in self._purposes:
            state = self._scope.get(purpose)
            if state is None or state.resolved:
                continue
            if self._scope.apply(purpose, EXPIRED) is None:
                continue
            await self._persist(purpose, state, EXPIRED, reason="call_ended")
            expired.append(purpose)
        return expired

    async def _persist(
        self,
        purpose: str,
        state,
        decision: str,
        *,
        intent: str | None = None,
        reason: str | None = None,
        utterance: str | None = None,
        confidence: float | None = None,
    ) -> bool:
        if state is None:
            return False
        return await self._store.record(
            purpose=purpose,
            decision=decision,
            intent=intent,
            reason=reason,
            method=state.method,
            confidence=confidence,
            sequence=state.sequence,
            utterance=utterance,
        )

    @property
    def pending(self) -> bool:
        return any(
            state.decision in (PENDING, UNCLEAR)
            for state in self._scope.purposes.values()
        )
