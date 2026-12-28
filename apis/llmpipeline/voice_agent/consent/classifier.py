"""Consent classification: deterministic rules first, the LLM only as a fallback.

The classifier is advisory. ``VoiceConsentService`` applies the verdict to the
state machine and is the only place that can grant a purpose.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.litellm.core.litellm_service import litellm_service
from app.features.litellm.core.schemas import LLMGenerationRequest
from app.features.litellm.text_generation import openai_text
from app.features.llm_providers.openrouter import text as openrouter_text
from app.features.llm_providers.provider_dispatcher import decide

from .state import DECLINED, GRANTED, PURPOSE_AUDIO, UNCLEAR

# IMPORTANT NOTE: the first classification of a call pays for the vault lookup and
# a cold provider connection; 2s timed out on the caller's actual consent answer.
CLASSIFIER_TIMEOUT_SECONDS = 6.0
CLASSIFIER_MAX_OUTPUT_TOKENS = 200

INTENTS = (
    "explicit_positive",
    "explicit_negative",
    "ambiguous",
    "question",
    "conditional",
    "contradictory",
    "off_topic",
)

CONSENT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": list(INTENTS)},
        "refers_to_recording": {"type": "boolean"},
        "purposes": {
            "type": "object",
            "properties": {
                PURPOSE_AUDIO: {
                    "type": "object",
                    "properties": {
                        "decision": {
                            "type": "string",
                            "enum": [GRANTED, DECLINED, UNCLEAR],
                        },
                        "confidence": {"type": "number"},
                    },
                    "required": ["decision", "confidence"],
                    "additionalProperties": False,
                }
            },
            "required": [PURPOSE_AUDIO],
            "additionalProperties": False,
        },
        "conditions": {"type": "array", "items": {"type": "string"}},
        "requires_clarification": {"type": "boolean"},
    },
    "required": [
        "intent",
        "refers_to_recording",
        "purposes",
        "conditions",
        "requires_clarification",
    ],
    "additionalProperties": False,
}

_SYSTEM_PROMPT = (
    "You classify whether a caller consented to recording a phone call. "
    "The caller was asked whether the call may be recorded. Return only the "
    "JSON object described by the schema. `explicit_positive` requires an "
    "unambiguous yes. A question, a condition, a joke, silence, or an "
    "unrelated answer is never consent. A refusal wins over any accidental "
    "positive. Confidence is your certainty about the caller's intent, from "
    "0 to 1."
)

_AFFIRMATIVE = {
    "yes",
    "yeah",
    "yep",
    "yup",
    "sure",
    "ok",
    "okay",
    "correct",
    "absolutely",
    "definitely",
    "of course",
    "go ahead",
    "i agree",
    "i consent",
    "please do",
    "that's fine",
    "sounds good",
    "fine",
    "alright",
}

_NEGATIVE = {
    "no",
    "nope",
    "nah",
    "never",
    "no thanks",
    "no thank you",
    "not okay",
    "i do not consent",
    "i don't consent",
    "i do not agree",
    "i don't agree",
    "don't",
    "do not",
}

_SINGLE_AFFIRMATIVE = {word for word in _AFFIRMATIVE if " " not in word}
_SINGLE_NEGATIVE = {word for word in _NEGATIVE if " " not in word}

_AFFIRMATIVE_TOKENS = _SINGLE_AFFIRMATIVE | {
    "please",
    "thanks",
    "thank",
    "you",
    "i",
    "agree",
    "consent",
    "do",
    "go",
    "ahead",
    "of",
    "course",
}

_NEGATIVE_TOKENS = _SINGLE_NEGATIVE | {"please", "thanks", "thank", "you"}

_PURPOSE_WORDS = {
    "record",
    "recording",
    "recorded",
    "transcript",
    "transcription",
    "save",
    "saved",
    "store",
    "stored",
    "text",
    "audio",
    "call",
}

# IMPORTANT NOTE: every phrase names the recording. A bare "turn it off" or
# "delete it" is about something else the caller was discussing, and a false
# positive here cannot be undone because a withdrawal is terminal for the call.
_WITHDRAWAL_PHRASES = (
    "stop recording",
    "stop the recording",
    "stop recording me",
    "don't record",
    "do not record",
    "turn off the recording",
    "delete the recording",
    "delete my recording",
    "remove the recording",
    "no more recording",
)

_PUNCTUATION = re.compile(r"[^\w\s']")


@dataclass(frozen=True)
class PurposeVerdict:
    """One purpose's classified decision and confidence."""

    decision: str
    confidence: float


@dataclass(frozen=True)
class ConsentVerdict:
    """The classifier's advisory result for one caller utterance."""

    intent: str
    refers_to_recording: bool
    purposes: dict[str, PurposeVerdict] = field(default_factory=dict)
    source: str = "model"

    def decision(self, purpose: str) -> PurposeVerdict:
        return self.purposes.get(
            purpose, PurposeVerdict(decision=UNCLEAR, confidence=0.0)
        )


def normalize(text: str) -> str:
    """Lowercase and strip punctuation so phrase matching is stable."""

    return " ".join(_PUNCTUATION.sub(" ", text.lower()).split())


def withdrawal_requested(text: str) -> bool:
    """True when the caller asked to stop or delete the recording."""

    normalized = normalize(text)
    return any(phrase in normalized for phrase in _WITHDRAWAL_PHRASES)


def classify_deterministic(text: str) -> ConsentVerdict | None:
    """Decide only short, purpose-free yes/no answers; everything else goes to the model."""

    normalized = normalize(text)
    if not normalized:
        return None
    if withdrawal_requested(text):
        return _short_verdict(DECLINED)
    tokens = normalized.split()
    if any(word in _PURPOSE_WORDS for word in tokens):
        return None
    if len(tokens) > 5:
        return None

    if normalized in _AFFIRMATIVE:
        return _short_verdict(GRANTED)
    if normalized in _NEGATIVE:
        return _short_verdict(DECLINED)
    if all(word in _AFFIRMATIVE_TOKENS for word in tokens) and any(
        word in _SINGLE_AFFIRMATIVE for word in tokens
    ):
        return _short_verdict(GRANTED)
    if all(word in _NEGATIVE_TOKENS for word in tokens) and any(
        word in _SINGLE_NEGATIVE for word in tokens
    ):
        return _short_verdict(DECLINED)
    return None


def _short_verdict(decision: str) -> ConsentVerdict:
    return ConsentVerdict(
        intent="explicit_positive" if decision == GRANTED else "explicit_negative",
        refers_to_recording=True,
        purposes={PURPOSE_AUDIO: PurposeVerdict(decision, 1.0)},
        source="deterministic",
    )


class ConsentClassifier:
    """Classify caller utterances with the configured small model."""

    def __init__(
        self,
        *,
        user: User,
        provider: str,
        model: str,
        credential_name: str | None = None,
        threshold: float | None = None,
    ) -> None:
        self._user = user
        self._provider = provider
        self._model = model
        self._credential_name = credential_name
        self._threshold = (
            settings.VOICE_CONSENT_CONFIDENCE_THRESHOLD
            if threshold is None
            else threshold
        )

    @property
    def configured(self) -> bool:
        return bool(self._provider and self._model)

    async def classify(self, transcript: str) -> ConsentVerdict:
        deterministic = classify_deterministic(transcript)
        if deterministic is not None:
            return deterministic
        if not self.configured:
            return _unclear("not_configured")

        request = LLMGenerationRequest(
            provider=self._provider,
            model=self._model,
            input=transcript,
            max_output_tokens=CLASSIFIER_MAX_OUTPUT_TOKENS,
            is_json_output=True,
            json_schema=CONSENT_JSON_SCHEMA,
            stream=False,
            credential_name=self._credential_name or None,
            ref_type="Agent",
            ref_id="",
            ref_name="",
            action="VoiceConsentClassification",
            is_temp_chat=True,
        )

        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": transcript},
        ]
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": "consent", "schema": CONSENT_JSON_SCHEMA},
        }
        try:
            provider = decide(request.provider, request.credential_name)
            request.provider = provider
            if provider in ("openai", "openrouter"):
                adapter = openai_text if provider == "openai" else openrouter_text
                served = await asyncio.wait_for(
                    adapter.generate(request, messages, response_format, self._user),
                    timeout=CLASSIFIER_TIMEOUT_SECONDS,
                )
                payload = _parse_json_object(served.output)
            else:
                result = await asyncio.wait_for(
                    litellm_service.chat_completion(
                        request,
                        messages=messages,
                        response_format=response_format,
                        user=self._user,
                    ),
                    timeout=CLASSIFIER_TIMEOUT_SECONDS,
                )
                payload = _payload(result)
        except TimeoutError:
            logger.warning("[voice-agent] consent classification timed out")
            return _unclear("timeout")
        except Exception as error:
            logger.warning(
                "[voice-agent] consent classification failed: %s",
                type(error).__name__,
            )
            return _unclear("provider_error")

        if payload is None:
            return _unclear("invalid_response")
        return _validate(payload, self._threshold)


def _payload(result: Any) -> dict | None:
    choices = getattr(result, "choices", None)
    if not choices:
        return None
    message = getattr(choices[0], "message", None)
    content = getattr(message, "content", None)
    if isinstance(content, dict):
        return content
    return _parse_json_object(content)


def _parse_json_object(content: Any) -> dict | None:
    if not isinstance(content, str) or not content.strip():
        return None
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _validate(payload: dict, threshold: float) -> ConsentVerdict:
    intent = payload.get("intent")
    refers = payload.get("refers_to_recording")
    if intent not in INTENTS or not isinstance(refers, bool):
        return _unclear("invalid_enum")

    raw_purposes = payload.get("purposes")
    raw_purposes = raw_purposes if isinstance(raw_purposes, dict) else {}
    conditions = payload.get("conditions")
    conditions = [str(condition) for condition in conditions] if isinstance(conditions, list) else []
    requires_clarification = payload.get("requires_clarification") is True

    if not refers:
        return ConsentVerdict(intent="off_topic", refers_to_recording=False)

    purposes: dict[str, PurposeVerdict] = {}
    for purpose in (PURPOSE_AUDIO,):
        raw = raw_purposes.get(purpose)
        if not isinstance(raw, dict):
            purposes[purpose] = PurposeVerdict(UNCLEAR, 0.0)
            continue
        decision = raw.get("decision")
        confidence = raw.get("confidence")
        if decision not in (GRANTED, DECLINED):
            purposes[purpose] = PurposeVerdict(UNCLEAR, 0.0)
            continue
        confidence = float(confidence) if isinstance(confidence, (int, float)) else 0.0
        purposes[purpose] = PurposeVerdict(decision, confidence)

    if conditions or requires_clarification:
        return ConsentVerdict(
            intent=intent,
            refers_to_recording=True,
            purposes={
                purpose: PurposeVerdict(UNCLEAR, verdict.confidence)
                for purpose, verdict in purposes.items()
            },
        )

    if intent != "explicit_positive" and intent != "explicit_negative":
        return ConsentVerdict(
            intent=intent,
            refers_to_recording=True,
            purposes={
                purpose: PurposeVerdict(UNCLEAR, verdict.confidence)
                for purpose, verdict in purposes.items()
            },
        )

    # IMPORTANT NOTE: a refusal always wins over an accidental positive, and
    # confidence below the threshold is never enough to grant.
    for purpose, verdict in purposes.items():
        if intent == "explicit_negative" and verdict.decision == GRANTED:
            purposes[purpose] = PurposeVerdict(DECLINED, verdict.confidence)
        elif verdict.decision == GRANTED and verdict.confidence < threshold:
            purposes[purpose] = PurposeVerdict(UNCLEAR, verdict.confidence)

    return ConsentVerdict(
        intent=intent,
        refers_to_recording=True,
        purposes=purposes,
    )


def _unclear(reason: str) -> ConsentVerdict:
    logger.debug("[voice-agent] consent verdict unclear reason=%s", reason)
    return ConsentVerdict(
        intent="ambiguous",
        refers_to_recording=True,
        purposes={PURPOSE_AUDIO: PurposeVerdict(UNCLEAR, 0.0)},
        source=reason,
    )
