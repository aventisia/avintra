"""Policy-driven PII redaction for voice transcripts and webhook payloads.

Detection is deliberately conservative: a category only redacts a value that
matches its format and, where the format has one, its checksum. Original values
are never logged or retained; matches are replaced with a stable marker and
counted for audit.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

SUPPORTED_CATEGORIES: tuple[str, ...] = (
    "email",
    "phone",
    "credit_card",
    "ssn",
    "iban",
)

# IMPORTANT NOTE: order matters. Structured numbers are replaced before the
# broader phone detector can see them.
_EMAIL = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w-])"
)
_SSN = re.compile(r"(?<!\d)(\d{3})-(\d{2})-(\d{4})(?!\d)")
_IBAN = re.compile(
    r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]){10,30}(?![A-Z0-9])",
    re.IGNORECASE,
)
_CREDIT_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_PHONE = re.compile(
    r"(?<![\w+-])(?:\+\d{1,3}[\s.-]?)?"
    r"(?:\(\d{2,4}\)|\d{2,4})[\s.-]?"
    r"\d{3,4}[\s.-]?"
    r"\d{3,4}(?![\w-])"
)

# IMPORTANT NOTE: protocol objects keep these keys intact so redacted frames still
# replay correctly in the transcript UI.
_IDENTIFIER_KEYS = frozenset(
    {
        "id",
        "type",
        "role",
        "name",
        "model",
        "provider",
        "status",
        "approval",
        "tool_call_id",
        "conversation_id",
        "call_id",
        "turn_id",
        "trace_id",
        "created_at",
        "createdAt",
        "message_id",
    }
)


@dataclass(frozen=True)
class RedactionPolicy:
    """The effective redaction policy for one voice turn or webhook delivery."""

    enabled: bool = True
    categories: tuple[str, ...] = SUPPORTED_CATEGORIES
    source: str = "default"

    @property
    def active(self) -> bool:
        return self.enabled and bool(self.categories)

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any] | None) -> "RedactionPolicy":
        """Build the effective policy from the voice agent settings sent by WorkspaceAPIs.

        A missing or malformed policy resolves to the privacy-safe default: every
        supported category is redacted.
        """

        if not isinstance(settings, Mapping):
            return cls()

        enabled = settings.get("enabled")
        if not isinstance(enabled, bool):
            enabled = True

        raw_categories = settings.get("categories")
        categories = (
            _normalize_categories(raw_categories)
            if isinstance(raw_categories, (list, tuple))
            else SUPPORTED_CATEGORIES
        )
        if not categories:
            categories = SUPPORTED_CATEGORIES

        return cls(enabled=enabled, categories=categories, source="agent")


def redact_text(text: str, policy: RedactionPolicy) -> tuple[str, dict[str, int]]:
    """Return ``text`` with matching PII replaced and per-category match counts."""

    if not text or not policy.active:
        return text, {}

    counts: dict[str, int] = {}
    selected = set(policy.categories)

    if "email" in selected:
        text = _substitute(_EMAIL, "email", text, counts)
    if "credit_card" in selected:
        text = _substitute(_CREDIT_CARD, "credit_card", text, counts, _is_luhn_valid)
    if "iban" in selected:
        text = _substitute(_IBAN, "iban", text, counts, _is_iban_valid)
    if "ssn" in selected:
        text = _substitute(_SSN, "ssn", text, counts, _is_ssn_valid)
    if "phone" in selected:
        text = _substitute(_PHONE, "phone", text, counts, _is_phone_valid)

    return text, counts


def redact_frames(
    frames: Iterable[dict[str, Any]],
    policy: RedactionPolicy,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Return a redacted copy of persisted UI transcript frames.

    Consecutive assistant text deltas are redacted as one string, so a value
    split across streamed chunks cannot survive in the stored frames.
    """

    result = copy.deepcopy(list(frames))
    if not result or not policy.active:
        return result, {}

    counts: dict[str, int] = {}
    delta_run: list[dict[str, Any]] = []

    for frame in result:
        if frame.get("type") == "delta" and isinstance(frame.get("output"), str):
            delta_run.append(frame)
            continue

        _flush_delta_run(delta_run, policy, counts)
        delta_run = []
        redact_structure(frame, policy, counts)

    _flush_delta_run(delta_run, policy, counts)
    return result, counts


def redaction_audit(counts: Mapping[str, int]) -> dict[str, Any] | None:
    """Build the transcript-row audit metadata, or ``None`` when nothing matched."""

    ordered = {
        category: counts[category]
        for category in SUPPORTED_CATEGORIES
        if counts.get(category)
    }
    if not ordered:
        return None

    return {"categories": ordered, "total": sum(ordered.values())}


def redaction_summary(counts: Mapping[str, int], policy: RedactionPolicy) -> dict[str, Any]:
    """Build the webhook payload summary that tells the receiver what was redacted."""

    audit = redaction_audit(counts)
    return {
        "redacted": audit is not None,
        "categories": audit["categories"] if audit else {},
        "total": audit["total"] if audit else 0,
        "source": policy.source,
    }


def add_counts(*sources: Mapping[str, int]) -> dict[str, int]:
    """Add several audit count maps, keeping only non-zero categories."""

    total: dict[str, int] = {}
    for source in sources:
        for category, count in source.items():
            if count > 0:
                total[category] = total.get(category, 0) + count
    return total


def _normalize_categories(raw_categories: Iterable[Any]) -> tuple[str, ...]:
    seen: list[str] = []
    for category in raw_categories:
        if not isinstance(category, str):
            continue
        normalized = category.strip().lower()
        if normalized in SUPPORTED_CATEGORIES and normalized not in seen:
            seen.append(normalized)
    return tuple(seen)


def _substitute(
    pattern: re.Pattern[str],
    category: str,
    text: str,
    counts: dict[str, int],
    validator: Any = None,
) -> str:
    def replace(match: re.Match[str]) -> str:
        value = match.group(0)
        if validator is not None and not validator(match):
            return value
        counts[category] = counts.get(category, 0) + 1
        return f"[REDACTED:{category}]"

    return pattern.sub(replace, text)


def _flush_delta_run(
    frames: list[dict[str, Any]],
    policy: RedactionPolicy,
    counts: dict[str, int],
) -> None:
    if not frames:
        return

    joined = "".join(str(frame.get("output") or "") for frame in frames)
    redacted, audit = redact_text(joined, policy)
    for category, count in audit.items():
        counts[category] = counts.get(category, 0) + count

    if redacted == joined:
        return

    for frame in frames[:-1]:
        frame["output"] = ""
    frames[-1]["output"] = redacted


def redact_structure(
    value: Any,
    policy: RedactionPolicy,
    counts: dict[str, int],
) -> None:
    """Replace PII in every string value of a nested structure, in place."""

    if isinstance(value, dict):
        for key, item in value.items():
            if key in _IDENTIFIER_KEYS:
                continue
            if isinstance(item, str):
                value[key], audit = redact_text(item, policy)
                for category, count in audit.items():
                    counts[category] = counts.get(category, 0) + count
            else:
                redact_structure(item, policy, counts)
    elif isinstance(value, list):
        for item in value:
            redact_structure(item, policy, counts)


def _is_luhn_valid(match: re.Match[str]) -> bool:
    digits = re.sub(r"\D", "", match.group(0))
    if not 13 <= len(digits) <= 19 or len(set(digits)) == 1:
        return False

    total = 0
    for index, character in enumerate(reversed(digits)):
        digit = int(character)
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _is_iban_valid(match: re.Match[str]) -> bool:
    compact = re.sub(r"\s", "", match.group(0)).upper()
    if not 15 <= len(compact) <= 34:
        return False

    rearranged = compact[4:] + compact[:4]
    try:
        numeric = "".join(str(int(character, 36)) for character in rearranged)
    except ValueError:
        return False
    return int(numeric) % 97 == 1


def _is_ssn_valid(match: re.Match[str]) -> bool:
    area, group, serial = match.group(1), match.group(2), match.group(3)
    return area not in {"000", "666"} and not area.startswith("9") and group != "00" and serial != "0000"


def _is_phone_valid(match: re.Match[str]) -> bool:
    value = match.group(0)
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        return False

    # IMPORTANT NOTE: a short bare digit run is far more likely a date, order id, or code.
    return len(digits) >= 10 or re.search(r"[+().\s-]", value) is not None
