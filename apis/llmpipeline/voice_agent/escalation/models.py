"""Escalation settings resolved by WorkspaceAPIs for one voice agent version.

The worker only parses the resolved array: legacy migration, destination
composition, and validation already happened server-side. A SIP destination
carries the resolved ``sipCallTo`` only; the tenant Twilio account and
telephony values never cross to the worker.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PHONE = "phone"
SIP = "sip"
MAX_RULES = 10
MAX_LAST_FALLBACK_EMAIL_LENGTH = 254
TRANSFER_TOOL_NAME = "transfer_to_human"

_LAST_FALLBACK_EMAIL_PATTERN = re.compile(
    r"[^\s@,;<>()\[\]]+@[^\s@,;<>()\[\]]+\.[^\s@,;<>()\[\]]+"
)


@dataclass(frozen=True)
class PhoneDestination:
    number: str


@dataclass(frozen=True)
class SipDestination:
    sip_call_to: str
    dtmf: str | None = None


@dataclass(frozen=True)
class Destination:
    type: str
    phone: PhoneDestination | None = None
    sip: SipDestination | None = None

    @property
    def target(self) -> str:
        if self.phone is not None:
            return self.phone.number
        if self.sip is not None:
            return self.sip.sip_call_to
        return ""

    @property
    def dtmf(self) -> str | None:
        return self.sip.dtmf if self.sip is not None else None


@dataclass(frozen=True)
class EscalationRule:
    id: str
    type: str
    label: str
    condition: str
    destination: Destination
    fallback: Destination | None = None


@dataclass(frozen=True)
class LastFallback:
    email: str


@dataclass(frozen=True)
class LastFallbackRequest:
    support_email: str
    fallback_message: str
    ends_call: bool = False


@dataclass(frozen=True)
class TransferOutcome:
    ok: bool
    code: str
    destination_type: str
    last_fallback: LastFallbackRequest | None = None


@dataclass(frozen=True)
class EscalationSettings:
    enabled: bool = False
    rules: tuple[EscalationRule, ...] = ()
    fallback: str = "reprompt"
    fallback_message: str = ""
    last_fallback: LastFallback | None = None

    @property
    def active(self) -> bool:
        return self.enabled and bool(self.rules)


def parse_settings(raw: object) -> EscalationSettings:
    """Parse the ``escalation`` object of the resolved voice agent settings."""

    if not isinstance(raw, dict):
        return EscalationSettings()
    rules = tuple(
        rule
        for item in raw.get("rules") or []
        if (rule := _parse_rule(item)) is not None
    )[:MAX_RULES]
    enabled = bool(raw.get("enabled")) and bool(rules)
    return EscalationSettings(
        enabled=enabled,
        rules=rules,
        fallback=str(raw.get("fallback") or "reprompt").strip().lower(),
        fallback_message=str(raw.get("fallbackMessage") or "").strip(),
        last_fallback=_parse_last_fallback(raw.get("lastFallback")) if enabled else None,
    )


def _parse_last_fallback(raw: object) -> LastFallback | None:
    if not isinstance(raw, dict) or not raw.get("enabled"):
        return None
    email = str(raw.get("email") or "").strip()
    if (
        not email
        or len(email) > MAX_LAST_FALLBACK_EMAIL_LENGTH
        or _has_control_character(email)
        or _LAST_FALLBACK_EMAIL_PATTERN.fullmatch(email) is None
    ):
        return None
    return LastFallback(email=email)


def _has_control_character(value: str) -> bool:
    return any(
        ord(character) <= 0x1F or 0x7F <= ord(character) <= 0x9F
        for character in value
    )


def _parse_rule(raw: object) -> EscalationRule | None:
    if not isinstance(raw, dict):
        return None
    destination = _parse_destination(raw)
    if destination is None:
        return None
    fallback_raw = raw.get("fallbackDestination")
    return EscalationRule(
        id=str(raw.get("id") or "").strip(),
        type=destination.type,
        label=str(raw.get("label") or "").strip() or destination.type,
        condition=str(raw.get("condition") or "").strip(),
        destination=destination,
        fallback=_parse_destination(fallback_raw) if isinstance(fallback_raw, dict) else None,
    )


def _parse_destination(raw: dict) -> Destination | None:
    destination_type = str(raw.get("type") or "").strip().lower()
    if destination_type == PHONE:
        phone = raw.get("phone")
        number = str(phone.get("number") or "").strip() if isinstance(phone, dict) else ""
        if not number:
            return None
        return Destination(type=PHONE, phone=PhoneDestination(number=number))
    if destination_type == SIP:
        sip = raw.get("sip")
        if not isinstance(sip, dict):
            return None
        sip_call_to = str(sip.get("sipCallTo") or "").strip()
        return Destination(
            type=SIP,
            sip=SipDestination(
                sip_call_to=sip_call_to,
                dtmf=(str(sip.get("dtmf") or "").strip() or None),
            ),
        )
    return None
