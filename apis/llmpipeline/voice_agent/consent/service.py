"""Server-side consent authority for one voice call.

Only this module can produce a ``ConsentGrant``, and the recording module
refuses to start recording without one. The normal chat LLM never touches it.
The decisions live in memory for the call and are published to the caller UI;
nothing is stored in Azure.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.redaction.policy import RedactionPolicy

from .classifier import ConsentClassifier, ConsentVerdict, withdrawal_requested
from .state import (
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
    """Prefer the platform classifier settings, else the agent's LLM, then its redaction model."""

    provider = settings.VOICE_CONSENT_CLASSIFIER_PROVIDER.strip()
    model = settings.VOICE_CONSENT_CLASSIFIER_MODEL.strip()
    credential_name = settings.VOICE_CONSENT_CLASSIFIER_CREDENTIAL_NAME.strip()

    if not (provider and model):
        llm = agent_settings.get("llm") or {}
        provider = str(llm.get("provider") or "")
        model = str(llm.get("model") or "")
        credential_name = str(llm.get("credentialName") or "")

    if not (provider and model):
        redaction_ai = RedactionPolicy.from_settings(agent_settings.get("redaction")).ai
        # IMPORTANT NOTE: a realtime agent has no pipeline LLM, so its configured
        # redaction model is the only text model the call can use for consent.
        if redaction_ai is not None:
            provider = redaction_ai.provider
            model = redaction_ai.model
            credential_name = redaction_ai.credential_name or ""

    return ConsentClassifier(
        user=user,
        provider=provider,
        model=model,
        credential_name=credential_name,
    )


class VoiceConsentService:
    """Owns the consent state and grants of one call."""

    def __init__(
        self,
        claims,
        agent_settings: dict,
        *,
        user: User,
        classifier: ConsentClassifier | None = None,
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
        self._max_attempts = (
            settings.VOICE_CONSENT_MAX_ATTEMPTS if max_attempts is None else max_attempts
        )
        self._grants: dict[str, ConsentGrant] = {}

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
            if self._scope.get(purpose) is None:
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
        return await self._apply(verdict)

    async def _apply(self, verdict: ConsentVerdict) -> ConsentOutcome:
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
                    outcome.expired.append(purpose)
                else:
                    outcome.unclear.append(purpose)
                continue

            if applied == GRANTED:
                self._grants[purpose] = ConsentGrant(
                    conversation_id=self._claims.conversation_id,
                    purpose=purpose,
                    method=state.method,
                )
                outcome.granted.append(purpose)
                continue

            outcome.declined.append(purpose)

        return outcome

    async def demote(self, purpose: str) -> None:
        """Remove a grant whose side effect failed."""

        state = self._scope.get(purpose)
        if state is None or state.decision != GRANTED:
            return
        # IMPORTANT NOTE: the caller did grant. A failed side effect is a system
        # failure, so it is never recorded as the caller declining.
        state.decision = GRANT_FAILED
        state.sequence += 1
        self._grants.pop(purpose, None)

    def begin_withdrawal(self, transcript: str) -> bool:
        """Mark consent withdrawn synchronously, before recording is stopped."""

        if not self.audio_granted or not withdrawal_requested(transcript):
            return False
        self._scope.apply(PURPOSE_AUDIO, WITHDRAWN)
        self._grants.pop(PURPOSE_AUDIO, None)
        return True

    async def expire_pending(self) -> list[str]:
        """Close any unresolved purpose at the end of the call."""

        expired: list[str] = []
        for purpose in self._purposes:
            state = self._scope.get(purpose)
            if state is None or state.resolved:
                continue
            if self._scope.apply(purpose, EXPIRED) is None:
                continue
            expired.append(purpose)
        return expired

    @property
    def pending(self) -> bool:
        return any(
            state.decision in (PENDING, UNCLEAR)
            for state in self._scope.purposes.values()
        )
