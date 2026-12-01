"""Consent state, classification, grants, and recording-gate tests.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_consent.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID

from app.features.auth.authenticated_user import User
from voice_agent.consent import classifier as classifier_module
from voice_agent.consent import state as consent_state
from voice_agent.consent.classifier import ConsentClassifier, ConsentVerdict, PurposeVerdict
from voice_agent.consent.gate import ConsentGate, REASK, RECORDING_ON
from voice_agent.consent.service import VoiceConsentService
from voice_agent.consent.state import (
    DECLINED,
    EXPIRED,
    GRANTED,
    GRANT_FAILED,
    PURPOSE_AUDIO,
    UNCLEAR,
    WITHDRAWN,
)
from voice_agent.metadata import VoiceJobClaims

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"


def _claims() -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id=CONVERSATION_ID,
        mode="live",
        space_id="",
        env_type="dev",
        worker_token="token",
        recording_enabled=True,
        tenant_container="voice-tenant",
    )


def _user() -> User:
    return User(
        user_id=USER_ID,
        username="tester",
        email="tester@example.com",
        roles=[],
        tenant_id=TENANT_ID,
        space_id=None,
        env_type="dev",
    )


class _FakeStore:
    def __init__(self, *, succeeds: bool = True) -> None:
        self.succeeds = succeeds
        self.events: list[dict] = []

    async def record(self, **kwargs) -> bool:
        self.events.append(kwargs)
        return self.succeeds


class _FakeClassifier:
    def __init__(self, verdicts: list[ConsentVerdict]) -> None:
        self._verdicts = list(verdicts)
        self.seen: list[str] = []

    async def classify(self, transcript: str) -> ConsentVerdict:
        self.seen.append(transcript)
        return self._verdicts.pop(0)


def _verdict(
    audio: str = UNCLEAR,
    *,
    intent: str = "explicit_positive",
    refers: bool = True,
) -> ConsentVerdict:
    return ConsentVerdict(
        intent=intent,
        refers_to_recording=refers,
        purposes={PURPOSE_AUDIO: PurposeVerdict(audio, 0.99)},
    )


def _service(
    *store: _FakeStore,
    verdicts: list[ConsentVerdict] | None = None,
    agent_settings: dict | None = None,
    max_attempts: int = 2,
) -> VoiceConsentService:
    return VoiceConsentService(
        _claims(),
        agent_settings or {"callRecording": True},
        user=_user(),
        classifier=_FakeClassifier(verdicts or []),
        store=store[0] if store else _FakeStore(),
        max_attempts=max_attempts,
    )


def test_state_starts_pending_and_records_a_withdrawal_terminal():
    scope = consent_state.ConsentScope.start()

    assert scope.awaiting is True
    assert scope.apply(PURPOSE_AUDIO, GRANTED) == GRANTED
    assert scope.apply(PURPOSE_AUDIO, DECLINED) == WITHDRAWN
    assert scope.apply(PURPOSE_AUDIO, GRANTED) is None
    assert scope.apply(PURPOSE_AUDIO, WITHDRAWN) is None


def test_state_declined_can_be_reversed_once():
    scope = consent_state.ConsentScope.start()

    assert scope.apply(PURPOSE_AUDIO, DECLINED) == DECLINED
    assert scope.apply(PURPOSE_AUDIO, DECLINED) is None
    assert scope.apply(PURPOSE_AUDIO, GRANTED) == GRANTED


def test_state_expiry_is_terminal():
    scope = consent_state.ConsentScope.start()

    assert scope.apply(PURPOSE_AUDIO, UNCLEAR) == UNCLEAR
    assert scope.apply(PURPOSE_AUDIO, EXPIRED) == EXPIRED
    assert scope.apply(PURPOSE_AUDIO, GRANTED) is None


def test_deterministic_yes_and_no_cover_the_recording_purpose():
    yes = classifier_module.classify_deterministic("Yes.")
    no = classifier_module.classify_deterministic("no thanks")

    assert yes is not None
    assert yes.decision(PURPOSE_AUDIO).decision == GRANTED
    assert no is not None
    assert no.decision(PURPOSE_AUDIO).decision == DECLINED


def test_deterministic_leaves_long_or_qualified_answers_to_the_model():
    assert classifier_module.classify_deterministic("record it but only part of the call") is None
    assert classifier_module.classify_deterministic("why do you need it") is None


def test_withdrawal_phrases_are_detected():
    assert classifier_module.withdrawal_requested("Please stop recording me.")
    assert classifier_module.withdrawal_requested("delete the recording")
    assert not classifier_module.withdrawal_requested("That sounds fine.")


def test_ambiguous_commands_never_withdraw():
    # A bare "turn it off" or "delete it" is about something else in the conversation.
    assert not classifier_module.withdrawal_requested("turn it off")
    assert not classifier_module.withdrawal_requested("delete it")
    assert not classifier_module.withdrawal_requested("turn off the music")


def test_unconfigured_classifier_never_grants(monkeypatch):
    service = _service()
    service._classifier = ConsentClassifier(
        user=_user(), provider="", model=""
    )

    outcome = asyncio.run(service.decide("record it if you want"))

    assert outcome is not None
    assert outcome.unclear
    assert service.authorize(PURPOSE_AUDIO) is None


def test_model_verdict_grants_only_above_threshold(monkeypatch):
    payload = {
        "intent": "explicit_positive",
        "refers_to_recording": True,
        "purposes": {
            "audio_recording": {"decision": "granted", "confidence": 0.95},
        },
        "conditions": [],
        "requires_clarification": False,
    }
    monkeypatch.setattr(
        classifier_module.litellm_service,
        "chat_completion",
        _completion(payload),
    )
    classifier = ConsentClassifier(
        user=_user(), provider="openai", model="small", threshold=0.8
    )

    verdict = asyncio.run(classifier.classify("that would be acceptable to me"))

    assert verdict.decision(PURPOSE_AUDIO).decision == GRANTED


def test_low_confidence_is_unclear(monkeypatch):
    payload = {
        "intent": "explicit_positive",
        "refers_to_recording": True,
        "purposes": {
            "audio_recording": {"decision": "granted", "confidence": 0.4},
        },
        "conditions": [],
        "requires_clarification": False,
    }
    monkeypatch.setattr(
        classifier_module.litellm_service,
        "chat_completion",
        _completion(payload),
    )
    classifier = ConsentClassifier(
        user=_user(), provider="openai", model="small", threshold=0.8
    )

    verdict = asyncio.run(classifier.classify("maybe"))

    assert verdict.decision(PURPOSE_AUDIO).decision == UNCLEAR


def test_conditions_and_clarification_are_unclear(monkeypatch):
    payload = {
        "intent": "conditional",
        "refers_to_recording": True,
        "purposes": {
            "audio_recording": {"decision": "granted", "confidence": 0.99},
        },
        "conditions": ["only if deleted in 30 days"],
        "requires_clarification": False,
    }
    monkeypatch.setattr(
        classifier_module.litellm_service,
        "chat_completion",
        _completion(payload),
    )
    classifier = ConsentClassifier(
        user=_user(), provider="openai", model="small", threshold=0.8
    )

    verdict = asyncio.run(classifier.classify("only if you delete it in 30 days"))

    assert verdict.decision(PURPOSE_AUDIO).decision == UNCLEAR


def _completion(payload: dict):
    async def complete(*_args, **_kwargs):
        message = SimpleNamespace(content=json.dumps(payload))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    return complete


def test_grant_is_persisted_before_it_is_issued():
    store = _FakeStore()
    service = _service(store, verdicts=[_verdict(GRANTED)])

    asyncio.run(service.begin())
    outcome = asyncio.run(service.decide("yes"))

    assert outcome is not None
    assert outcome.granted == [PURPOSE_AUDIO]
    assert [event["decision"] for event in store.events] == [GRANTED]
    grant = service.authorize(PURPOSE_AUDIO)
    assert grant is not None
    assert grant.conversation_id == CONVERSATION_ID


def test_failed_persistence_never_issues_a_grant():
    store = _FakeStore(succeeds=False)
    service = _service(store, verdicts=[_verdict(GRANTED)])

    outcome = asyncio.run(service.decide("yes"))

    assert outcome is not None
    assert outcome.unclear
    assert service.authorize(PURPOSE_AUDIO) is None
    assert service.awaiting is True


def test_store_writes_the_consent_sidecar(monkeypatch):
    from voice_agent.consent.service import ConsentStore

    written: list[dict] = []

    def fake_write(_claims, purposes):
        written.append(purposes)
        return True

    monkeypatch.setattr(
        "voice_agent.recording_redaction.write_consent_state", fake_write
    )

    stored = asyncio.run(
        ConsentStore(_claims()).record(
            purpose=PURPOSE_AUDIO,
            decision=GRANTED,
            intent="explicit_positive",
            method="voice",
            confidence=1.0,
            sequence=1,
            utterance="yes",
        )
    )

    assert stored is True
    assert written[0][PURPOSE_AUDIO]["decision"] == GRANTED
    assert written[0][PURPOSE_AUDIO]["utterance"] == "yes"


def test_store_drops_a_decision_the_sidecar_could_not_keep(monkeypatch):
    from voice_agent.consent.service import ConsentStore

    def fake_write(_claims, _purposes):
        return False

    monkeypatch.setattr(
        "voice_agent.recording_redaction.write_consent_state", fake_write
    )
    store = ConsentStore(_claims())

    stored = asyncio.run(
        store.record(
            purpose=PURPOSE_AUDIO,
            decision=GRANTED,
            intent="explicit_positive",
            method="voice",
            confidence=1.0,
            sequence=1,
            utterance="yes",
        )
    )

    assert stored is False
    assert store._purposes == {}


def test_consent_sidecar_matches_the_workspace_contract(monkeypatch):
    from voice_agent import recording_redaction

    captured: dict = {}

    def fake_upload(_claims, blob_name, payload):
        captured["blob"] = blob_name
        captured["payload"] = payload
        return True

    monkeypatch.setattr(recording_redaction, "_upload_json", fake_upload)
    claims = _claims()

    written = recording_redaction.write_consent_state(
        claims, {PURPOSE_AUDIO: {"decision": GRANTED}}
    )

    assert written is True
    assert captured["blob"] == f"recordings/{claims.conversation_id}.consent.json"
    assert captured["payload"]["purposes"][PURPOSE_AUDIO]["decision"] == GRANTED
    assert captured["payload"]["updatedAt"]


def test_failed_waiver_persistence_never_issues_a_grant():
    service = VoiceConsentService(
        _claims(),
        {"callRecording": True, "callRecordingConsentRequired": False},
        user=_user(),
        store=_FakeStore(succeeds=False),
        classifier=_FakeClassifier([]),
    )

    asyncio.run(service.begin())

    assert service.audio_granted is False
    assert service.authorize(PURPOSE_AUDIO) is None


def test_unclear_budget_expires_and_never_grants():
    service = _service(
        verdicts=[_verdict(), _verdict()],
        max_attempts=2,
    )

    first = asyncio.run(service.decide("hmm"))
    second = asyncio.run(service.decide("what?"))

    assert first is not None and first.unclear
    assert second is not None and second.expired
    assert service.authorize(PURPOSE_AUDIO) is None


def test_withdrawal_stops_and_blocks_further_grants():
    service = _service(verdicts=[_verdict(GRANTED)])
    asyncio.run(service.decide("yes"))

    assert service.begin_withdrawal("stop recording") is True
    assert service.audio_granted is False
    assert service.authorize(PURPOSE_AUDIO) is None
    asyncio.run(service.persist_withdrawal("stop recording"))
    assert service.decision(PURPOSE_AUDIO) == WITHDRAWN


def test_failed_side_effect_is_never_recorded_as_the_caller_declining():
    store = _FakeStore()
    service = _service(store, verdicts=[_verdict(GRANTED)])
    asyncio.run(service.decide("yes"))

    asyncio.run(service.demote(PURPOSE_AUDIO, "egress_failed"))

    assert service.decision(PURPOSE_AUDIO) == GRANT_FAILED
    assert service.authorize(PURPOSE_AUDIO) is None
    assert service.awaiting is False
    assert [event["decision"] for event in store.events] == [GRANTED, GRANT_FAILED]
    [demoted] = store.events[-1:]
    assert demoted["reason"] == "egress_failed"
    assert demoted["intent"] is None


def test_waiver_grants_without_asking():
    store = _FakeStore()
    service = VoiceConsentService(
        _claims(),
        {"callRecording": True, "callRecordingConsentRequired": False},
        user=_user(),
        store=store,
    )

    asyncio.run(service.begin())

    assert service.requires_disclosure is False
    assert service.audio_granted is True
    assert service.authorize(PURPOSE_AUDIO).method == "waiver"
    assert {event["method"] for event in store.events} == {"waiver"}


def test_agent_without_recording_needs_no_consent():
    service = VoiceConsentService(
        _claims(),
        {"callRecording": False, "callRecordingConsentRequired": True},
        user=_user(),
        store=_FakeStore(),
        classifier=_FakeClassifier([]),
    )

    assert service.purposes == ()
    assert service.requires_disclosure is False


def test_gate_reasks_then_confirms_and_adds_the_introduction_once():
    service = _service(
        verdicts=[_verdict(), _verdict(GRANTED)],
        max_attempts=2,
    )
    gate = ConsentGate(service, introduction="I am Ava.")

    first = asyncio.run(gate.handle_turn("hmm"))
    second = asyncio.run(gate.handle_turn("yes"))

    assert first == REASK
    assert second is not None
    assert RECORDING_ON in second
    assert second.endswith("I am Ava.")
    assert asyncio.run(gate.handle_turn("what is the weather")) is None


def test_gate_off_topic_turn_is_answered_normally():
    service = _service(verdicts=[_verdict(intent="off_topic", refers=False)])
    gate = ConsentGate(service)

    assert asyncio.run(gate.handle_turn("what is your name")) is None
    assert service.awaiting is True
