"""Consent state, classification, grants, and recording-gate tests.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_consent.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.features.auth.authenticated_user import User
from app.features.litellm.text_generation.openai_text import OpenAIText
from voice_agent.consent import classifier as classifier_module
from voice_agent.consent import state as consent_state
from voice_agent.consent.classifier import ConsentClassifier, ConsentVerdict, PurposeVerdict
from voice_agent.consent.gate import ConsentGate, REASK
from voice_agent.consent.service import VoiceConsentService, build_classifier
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
    *,
    verdicts: list[ConsentVerdict] | None = None,
    agent_settings: dict | None = None,
    max_attempts: int = 2,
) -> VoiceConsentService:
    return VoiceConsentService(
        _claims(),
        agent_settings or {"callRecording": True},
        user=_user(),
        classifier=_FakeClassifier(verdicts or []),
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


def test_deterministic_short_answers_do_not_wait_for_the_model():
    for answer in ("yes please", "yes I agree", "yeah sure", "okay thank you"):
        verdict = classifier_module.classify_deterministic(answer)
        assert verdict is not None, answer
        assert verdict.decision(PURPOSE_AUDIO).decision == GRANTED, answer

    for answer in ("no thanks", "nope", "no no", "no thank you"):
        verdict = classifier_module.classify_deterministic(answer)
        assert verdict is not None, answer
        assert verdict.decision(PURPOSE_AUDIO).decision == DECLINED, answer


@pytest.mark.parametrize(
    "answer", ["Yes... no, don't record", "yes, actually do not record this"]
)
def test_a_refusal_after_a_yes_in_one_answer_declines_without_the_model(answer):
    verdict = classifier_module.classify_deterministic(answer)

    assert verdict is not None
    assert verdict.decision(PURPOSE_AUDIO).decision == DECLINED


def test_deterministic_leaves_long_or_qualified_answers_to_the_model():
    assert classifier_module.classify_deterministic("record it but only part of the call") is None
    assert classifier_module.classify_deterministic("why do you need it") is None
    assert classifier_module.classify_deterministic("no problem") is None
    assert classifier_module.classify_deterministic("yes but") is None
    assert classifier_module.classify_deterministic("yes no") is None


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


def test_classifier_falls_back_to_the_redaction_model(monkeypatch):
    payload = {
        "intent": "explicit_positive",
        "refers_to_recording": True,
        "purposes": {
            "audio_recording": {"decision": "granted", "confidence": 0.95},
        },
        "conditions": [],
        "requires_clarification": False,
    }
    captured = {}

    async def complete(request, *_args, **_kwargs):
        captured["request"] = request
        return OpenAIText(json.dumps(payload), "stop", 0, 0)

    monkeypatch.setattr(classifier_module.openai_text, "generate", complete)
    classifier = build_classifier(
        {
            "redaction": {
                "ai": {
                    "provider": "openai",
                    "model": "small",
                    "credentialName": "cred",
                }
            }
        },
        _user(),
    )

    verdict = asyncio.run(classifier.classify("that would be acceptable to me"))

    assert verdict.decision(PURPOSE_AUDIO).decision == GRANTED
    assert captured["request"].provider == "openai"
    assert captured["request"].model == "small"
    assert captured["request"].credential_name == "cred"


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
    monkeypatch.setattr(classifier_module.openai_text, "generate", _completion(payload))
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
    monkeypatch.setattr(classifier_module.openai_text, "generate", _completion(payload))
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
    monkeypatch.setattr(classifier_module.openai_text, "generate", _completion(payload))
    classifier = ConsentClassifier(
        user=_user(), provider="openai", model="small", threshold=0.8
    )

    verdict = asyncio.run(classifier.classify("only if you delete it in 30 days"))

    assert verdict.decision(PURPOSE_AUDIO).decision == UNCLEAR


def _completion(payload: dict):
    async def complete(*_args, **_kwargs):
        return OpenAIText(json.dumps(payload), "stop", 0, 0)

    return complete


def test_a_non_openai_classifier_model_still_goes_through_litellm(monkeypatch):
    payload = {
        "intent": "explicit_positive",
        "refers_to_recording": True,
        "purposes": {"audio_recording": {"decision": "granted", "confidence": 0.95}},
        "conditions": [],
        "requires_clarification": False,
    }
    seen = {}

    async def complete(request, **_kwargs):
        seen["provider"] = request.provider
        message = SimpleNamespace(content=json.dumps(payload))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    async def refuse(*_args, **_kwargs):
        raise AssertionError("only OpenAI goes through the OpenAI library")

    monkeypatch.setattr(classifier_module.litellm_service, "chat_completion", complete)
    monkeypatch.setattr(classifier_module.openai_text, "generate", refuse)
    classifier = ConsentClassifier(user=_user(), provider="gemini", model="flash", threshold=0.8)

    verdict = asyncio.run(classifier.classify("that would be acceptable to me"))

    assert verdict.decision(PURPOSE_AUDIO).decision == GRANTED
    assert seen["provider"] == "gemini"


def test_openrouter_classifier_model_uses_the_openrouter_adapter(monkeypatch):
    payload = {
        "intent": "explicit_positive",
        "refers_to_recording": True,
        "purposes": {"audio_recording": {"decision": "granted", "confidence": 0.95}},
        "conditions": [],
        "requires_clarification": False,
    }
    seen = {}

    async def generate(request, messages, response_format, user):
        seen["provider"] = request.provider
        seen["model"] = request.model
        return OpenAIText(json.dumps(payload), "stop", 0, 0)

    async def refuse(*_args, **_kwargs):
        raise AssertionError("OpenRouter must not go through LiteLLM")

    monkeypatch.setattr(classifier_module.openrouter_text, "generate", generate)
    monkeypatch.setattr(classifier_module.litellm_service, "chat_completion", refuse)
    classifier = ConsentClassifier(
        user=_user(), provider="openrouter", model="openai/gpt-4o-mini", threshold=0.8
    )

    verdict = asyncio.run(classifier.classify("that would be acceptable to me"))

    assert verdict.decision(PURPOSE_AUDIO).decision == GRANTED
    assert seen == {"provider": "openrouter", "model": "openai/gpt-4o-mini"}


@pytest.mark.parametrize("provider", ["openrouter/foo", "openai/foo"])
def test_prefixed_classifier_provider_is_rejected_before_any_call(monkeypatch, provider):
    calls: list[int] = []

    async def record(*_args, **_kwargs):
        calls.append(1)
        raise AssertionError("an invalid provider must not reach any model call")

    monkeypatch.setattr(classifier_module.litellm_service, "chat_completion", record)
    monkeypatch.setattr(classifier_module.openai_text, "generate", record)
    monkeypatch.setattr(classifier_module.openrouter_text, "generate", record)
    classifier = ConsentClassifier(
        user=_user(),
        provider=provider,
        model="small",
        credential_name="attacker-cred",
        threshold=0.8,
    )

    verdict = asyncio.run(classifier.classify("that would be acceptable to me"))

    assert verdict.decision(PURPOSE_AUDIO).decision == UNCLEAR
    assert verdict.source == "provider_error"
    assert calls == []


def test_an_openai_classifier_failure_is_unclear_not_an_error(monkeypatch):
    async def fail(*_args, **_kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(classifier_module.openai_text, "generate", fail)
    classifier = ConsentClassifier(user=_user(), provider="openai", model="small", threshold=0.8)

    verdict = asyncio.run(classifier.classify("that would be acceptable to me"))

    assert verdict.decision(PURPOSE_AUDIO).decision == UNCLEAR


def test_a_grant_is_issued_as_soon_as_the_caller_agrees():
    service = _service(verdicts=[_verdict(GRANTED)])

    outcome = asyncio.run(service.decide("yes"))

    assert outcome is not None
    assert outcome.granted == [PURPOSE_AUDIO]
    grant = service.authorize(PURPOSE_AUDIO)
    assert grant is not None
    assert grant.conversation_id == CONVERSATION_ID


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
    assert service.decision(PURPOSE_AUDIO) == WITHDRAWN


def test_failed_side_effect_is_never_recorded_as_the_caller_declining():
    service = _service(verdicts=[_verdict(GRANTED)])
    asyncio.run(service.decide("yes"))

    asyncio.run(service.demote(PURPOSE_AUDIO))

    assert service.decision(PURPOSE_AUDIO) == GRANT_FAILED
    assert service.authorize(PURPOSE_AUDIO) is None
    assert service.awaiting is False


def test_waiver_grants_without_asking():
    service = VoiceConsentService(
        _claims(),
        {"callRecording": True, "callRecordingConsentRequired": False},
        user=_user(),
    )

    asyncio.run(service.begin())

    assert service.requires_disclosure is False
    assert service.audio_granted is True
    assert service.authorize(PURPOSE_AUDIO).method == "waiver"


def test_agent_without_recording_needs_no_consent():
    service = VoiceConsentService(
        _claims(),
        {"callRecording": False, "callRecordingConsentRequired": True},
        user=_user(),
        classifier=_FakeClassifier([]),
    )

    assert service.purposes == ()
    assert service.requires_disclosure is False


def test_gate_reasks_then_moves_straight_to_the_introduction():
    service = _service(
        verdicts=[_verdict(), _verdict(GRANTED)],
        max_attempts=2,
    )
    gate = ConsentGate(service, introduction="I am Ava.")

    first = asyncio.run(gate.handle_turn("hmm"))
    second = asyncio.run(gate.handle_turn("yes"))

    assert first == REASK
    assert second == "I am Ava."
    assert asyncio.run(gate.handle_turn("what is the weather")) is None


def test_gate_reports_the_introduction_once():
    service = _service(verdicts=[_verdict(GRANTED)])
    gate = ConsentGate(service, introduction="I am Ava.")
    calls: list[bool] = []
    gate.on_introduction = lambda: calls.append(True)

    assert asyncio.run(gate.handle_turn("yes")) == "I am Ava."
    assert asyncio.run(gate.handle_turn("what is the weather")) is None
    assert calls == [True]


def test_gate_leaves_the_resolved_reply_to_an_owner_that_speaks_it():
    service = _service(verdicts=[_verdict(GRANTED), _verdict(DECLINED)])
    spoken: list[str] = []

    def deliver(text: str) -> bool:
        spoken.append(text)
        return True

    gate = ConsentGate(service, introduction="I am Ava.")
    gate.deliver_resolved_reply = deliver

    assert asyncio.run(gate.handle_turn("yes")) is None
    assert spoken == ["I am Ava."]


def test_gate_still_returns_the_reply_when_the_owner_declines_it():
    service = _service(verdicts=[_verdict(GRANTED)])
    gate = ConsentGate(service, introduction="I am Ava.")
    gate.deliver_resolved_reply = lambda _text: False

    assert asyncio.run(gate.handle_turn("yes")) == "I am Ava."


def test_gate_never_hands_a_reask_to_the_owner():
    service = _service(verdicts=[_verdict()], max_attempts=2)
    gate = ConsentGate(service, introduction="I am Ava.")
    gate.deliver_resolved_reply = lambda _text: pytest.fail("reask is not resolved")

    assert asyncio.run(gate.handle_turn("hmm")) == REASK


def test_gate_never_announces_the_recording_decision():
    grant_service = _service(verdicts=[_verdict(GRANTED)])
    decline_service = _service(verdicts=[_verdict(DECLINED)])
    grant_gate = ConsentGate(grant_service)
    intro_gate = ConsentGate(decline_service, introduction="I am Ava.")

    assert asyncio.run(grant_gate.handle_turn("yes")) is None
    assert grant_gate.awaiting is False
    assert asyncio.run(intro_gate.handle_turn("no")) == "I am Ava."


def test_gate_off_topic_turn_is_answered_normally():
    service = _service(verdicts=[_verdict(intent="off_topic", refers=False)])
    gate = ConsentGate(service)

    assert asyncio.run(gate.handle_turn("what is your name")) is None
    assert service.awaiting is True


def test_an_openai_classifier_sends_the_user_credential_and_schema(monkeypatch):
    seen = {}

    async def complete(request, messages, response_format, user):
        seen.update(credential=request.credential_name, schema=response_format["json_schema"]["name"], user=user)
        return OpenAIText("{}", "stop", 0, 0)

    monkeypatch.setattr(classifier_module.openai_text, "generate", complete)
    owner = _user()
    classifier = ConsentClassifier(user=owner, provider="openai", model="small", credential_name="cred", threshold=0.8)

    asyncio.run(classifier.classify("that would be acceptable to me"))

    assert seen == {"credential": "cred", "schema": "consent", "user": owner}


def test_an_openai_classifier_timeout_is_unclear(monkeypatch):
    async def slow(*_args, **_kwargs):
        await asyncio.sleep(1)

    monkeypatch.setattr(classifier_module.openai_text, "generate", slow)
    monkeypatch.setattr(classifier_module, "CLASSIFIER_TIMEOUT_SECONDS", 0.01)
    classifier = ConsentClassifier(user=_user(), provider="openai", model="small", threshold=0.8)

    verdict = asyncio.run(classifier.classify("that would be acceptable to me"))

    assert verdict.decision(PURPOSE_AUDIO).decision == UNCLEAR
