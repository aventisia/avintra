"""Policy-driven PII redaction for voice transcripts, webhook payloads, recordings, and logs.

The service is intentionally small: regex/custom recognizers, configurable modes,
and mandatory log sanitization. Original sensitive values are never logged.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Iterable, Mapping

MAX_CATEGORIES = 25
MAX_NAME_LENGTH = 40
MAX_PATTERN_LENGTH = 200
MODES = {"mask", "partial_mask", "remove"}
RECORDING_REPLACEMENTS = {"silence", "beep"}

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

# Log sanitization must stay on even when an agent disables conversation/recording redaction.
_LOG_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "otp",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "apikey",
        "secret",
        "authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "x_api_key",
    }
)

_KNOWN_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "email": (
        re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w-])"),
    ),
    "phone": (
        re.compile(
            r"(?<![\w+-])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?![\w-])"
        ),
    ),
    "credit_card": (re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"),),
    "ssn": (re.compile(r"(?<!\d)(\d{3})-(\d{2})-(\d{4})(?!\d)"),),
    "iban": (re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]){10,30}(?![A-Z0-9])"),),
    "aadhaar": (re.compile(r"(?<!\d)[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?!\d)"),),
    "pan": (re.compile(r"(?<![A-Z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Z0-9])", re.IGNORECASE),),
    "upi": (re.compile(r"(?<![\w.-])[A-Za-z0-9.\-_]{2,}@[A-Za-z]{2,}(?![\w-])"),),
    "bank_account": (re.compile(r"(?<!\d)\d{9,18}(?!\d)"),),
    "passport": (re.compile(r"(?<![A-Z0-9])[A-PR-WYa-pr-wy][1-9]\d\s?\d{4}[1-9](?![A-Z0-9])"),),
    "password": (re.compile(r"(?i)(?:password|passwd|pwd)\s*[:=]\s*([^\s,;]+)"),),
    "otp": (re.compile(r"(?i)(?:otp|one[- ]time password|verification code)\s*[:=]?\s*(\d{4,8})(?!\d)"),),
    "api_key": (
        re.compile(r"(?i)\b(?:sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z\-_]{20,}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})\b"),
    ),
    "access_token": (re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*\b", re.IGNORECASE),),
}

_ENTITY_ALIASES = {
    "person": "person",
    "name": "person",
    "date_of_birth": "date_of_birth",
    "dob": "date_of_birth",
    "address": "address",
    "phone": "phone",
    "phone_number": "phone",
    "email": "email",
    "credit_card": "credit_card",
    "card": "credit_card",
    "bank_account": "bank_account",
    "upi": "upi",
    "upi_id": "upi",
    "aadhaar": "aadhaar",
    "pan": "pan",
    "passport": "passport",
    "password": "password",
    "otp": "otp",
    "api_key": "api_key",
    "access_token": "access_token",
    "token": "access_token",
    "ssn": "ssn",
    "iban": "iban",
}

_DEFAULT_ENTITY_FLAGS = {
    "person": False,
    "date_of_birth": False,
    "address": False,
    "phone": True,
    "email": True,
    "credit_card": True,
    "bank_account": False,
    "upi": False,
    "aadhaar": True,
    "pan": True,
    "passport": False,
    "password": True,
    "otp": True,
    "api_key": True,
    "access_token": True,
}


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _luhn_valid(value: str) -> bool:
    digits = _digits(value)
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char)
        if index % 2:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _iban_valid(value: str) -> bool:
    compact = value.replace(" ", "").upper()
    if not 15 <= len(compact) <= 34:
        return False
    rearranged = compact[4:] + compact[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


def _ssn_valid(value: str) -> bool:
    digits = _digits(value)
    if len(digits) != 9:
        return False
    area, group, serial = digits[:3], digits[3:5], digits[5:]
    return (
        area not in ("000", "666")
        and not area.startswith("9")
        and group != "00"
        and serial != "0000"
    )


def _phone_valid(value: str) -> bool:
    return 7 <= len(_digits(value)) <= 15


_VALIDATORS: dict[str, Callable[[str], bool]] = {
    "credit_card": _luhn_valid,
    "iban": _iban_valid,
    "ssn": _ssn_valid,
    "phone": _phone_valid,
}


@dataclass(frozen=True)
class RedactionRule:
    """One resolved category/matcher."""

    name: str
    patterns: tuple[re.Pattern[str], ...] = ()
    validator: Callable[[str], bool] | None = None

    @property
    def has_matchers(self) -> bool:
        return bool(self.patterns)


@dataclass(frozen=True)
class RedactionSpan:
    """Character range of one matched value in the original text."""

    start: int
    end: int
    category: str


@dataclass(frozen=True)
class RedactionPolicy:
    """Effective policy for one voice agent."""

    transcript_enabled: bool = True
    recording_enabled: bool = True
    user_messages_enabled: bool = True
    assistant_messages_enabled: bool = True
    transcript_frames_enabled: bool = True
    mode: str = "mask"
    recording_replacement: str = "silence"
    rules: tuple[RedactionRule, ...] = ()
    entity_flags: dict[str, bool] = field(default_factory=lambda: dict(_DEFAULT_ENTITY_FLAGS))
    source: str = "default"

    @property
    def active(self) -> bool:
        return self.transcript_enabled and any(rule.has_matchers for rule in self.rules)

    @property
    def recording_active(self) -> bool:
        return self.recording_enabled and any(rule.has_matchers for rule in self.rules)

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any] | None) -> "RedactionPolicy":
        if not isinstance(settings, Mapping):
            return cls(rules=(), source="default")

        explicit_entities = "entities" in settings or "Entities" in settings
        new_shape = explicit_entities or any(
            key in settings or alt in settings
            for key, alt in (
                ("mode", "Mode"),
                ("conversation", "Conversation"),
                ("recording", "Recording"),
            )
        )
        has_categories = "categories" in settings or "Categories" in settings

        enabled = _bool_setting(settings, "enabled", "Enabled", default=True)
        mode = _normalize_mode(settings.get("mode", settings.get("Mode")))
        conversation = _mapping(settings.get("conversation", settings.get("Conversation")))
        recording = _mapping(settings.get("recording", settings.get("Recording")))
        entities = _normalize_entities(settings.get("entities", settings.get("Entities")), new_shape=new_shape or explicit_entities)

        transcript_enabled = enabled and _bool_setting(
            conversation or settings, "enabled", "Enabled", default=True
        ) and _bool_setting(settings, "transcriptEnabled", "TranscriptEnabled", default=True)
        transcript_enabled = transcript_enabled and _bool_setting(
            conversation or settings, "transcripts", "Transcripts", default=True
        )
        user_enabled = _bool_setting(conversation or settings, "user_messages", "userMessages", default=True)
        assistant_enabled = _bool_setting(
            conversation or settings, "assistant_messages", "assistantMessages", default=True
        )
        frames_enabled = _bool_setting(conversation or settings, "transcripts", "Transcripts", default=True)

        recording_enabled = enabled and _bool_setting(
            recording or settings, "enabled", "Enabled", default=True
        ) and _bool_setting(settings, "recordingEnabled", "RecordingEnabled", default=True)
        replacement = str(
            (recording or {}).get("replacement")
            or (recording or {}).get("Replacement")
            or settings.get("recordingReplacement")
            or settings.get("RecordingReplacement")
            or "silence"
        ).strip().lower()
        if replacement not in RECORDING_REPLACEMENTS:
            replacement = "silence"

        categories = settings.get("categories", settings.get("Categories"))
        rules = _normalize_rules(
            categories,
            entities,
            new_shape=new_shape,
            has_categories=has_categories,
            explicit_entities=explicit_entities,
        )
        return cls(
            transcript_enabled=transcript_enabled,
            recording_enabled=recording_enabled,
            user_messages_enabled=user_enabled,
            assistant_messages_enabled=assistant_enabled,
            transcript_frames_enabled=frames_enabled,
            mode=mode,
            recording_replacement=replacement,
            rules=rules,
            entity_flags=entities,
            source="agent",
        )


def redact_text(
    text: str,
    policy: RedactionPolicy,
    *,
    speech: bool = False,
) -> tuple[str, dict[str, int]]:
    if not text:
        return text, {}
    enabled = policy.recording_enabled if speech else policy.transcript_enabled
    if not enabled:
        return text, {}

    counts: dict[str, int] = {}
    for rule in policy.rules:
        if not rule.has_matchers:
            continue
        for pattern in rule.patterns:
            text = _substitute(
                pattern,
                rule.name,
                text,
                counts,
                speech=speech,
                mode=policy.mode,
                validator=rule.validator,
            )
    return text, counts


def redaction_spans(
    text: str,
    policy: RedactionPolicy,
    *,
    speech: bool = False,
) -> list[RedactionSpan]:
    """Return the matched value ranges so the recording can mute only those."""
    if not text:
        return []
    enabled = policy.recording_enabled if speech else policy.transcript_enabled
    if not enabled:
        return []

    spans: list[RedactionSpan] = []
    seen_ranges: set[tuple[int, int]] = set()
    for rule in policy.rules:
        if not rule.has_matchers:
            continue
        for pattern in rule.patterns:
            for match in pattern.finditer(text):
                if rule.validator is not None and not rule.validator(match.group(0)):
                    continue
                start, end = match.span()
                if (start, end) in seen_ranges:
                    continue
                seen_ranges.add((start, end))
                spans.append(RedactionSpan(start, end, rule.name))
    spans.sort(key=lambda span: (span.start, span.end))
    return spans


def redact_frames(
    frames: Iterable[dict[str, Any]],
    policy: RedactionPolicy,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    result = copy.deepcopy(list(frames))
    if not result or not policy.active or not policy.transcript_frames_enabled:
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
    ordered = {name: count for name, count in counts.items() if count}
    if not ordered:
        return None
    return {"categories": ordered, "total": sum(ordered.values())}


def redaction_summary(counts: Mapping[str, int], policy: RedactionPolicy) -> dict[str, Any]:
    audit = redaction_audit(counts)
    return {
        "redacted": audit is not None,
        "categories": audit["categories"] if audit else {},
        "total": audit["total"] if audit else 0,
        "source": policy.source,
        "mode": policy.mode,
    }


def add_counts(*sources: Mapping[str, int]) -> dict[str, int]:
    total: dict[str, int] = {}
    for source in sources:
        for name, count in source.items():
            if count > 0:
                total[name] = total.get(name, 0) + count
    return total


_LOG_SECRET_PATTERN = re.compile(
    r"(?i)\b("
    + "|".join(re.escape(key) for key in sorted(_LOG_SENSITIVE_KEYS))
    + r")\b\s*[:=]\s*([^\s,;\"']+)"
)


def sanitize_log_text(text: str, *, policy: RedactionPolicy | None = None) -> str:
    """Redact common secrets/PII from log text. Always on."""
    if not text:
        return text
    effective = policy or _MANDATORY_LOG_POLICY
    redacted, _ = redact_text(text, effective)
    return _LOG_SECRET_PATTERN.sub(r"\1=[REDACTED]", redacted)


def sanitize_log_value(value: Any, *, policy: RedactionPolicy | None = None, _depth: int = 0) -> Any:
    if _depth > 6:
        return "[REDACTED]"
    if isinstance(value, str):
        return sanitize_log_text(value, policy=policy)
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for k, v in value.items():
            key = str(k)
            if key.strip().lower().replace("-", "_") in _LOG_SENSITIVE_KEYS:
                out[key] = "[REDACTED]"
            else:
                out[key] = sanitize_log_value(v, policy=policy, _depth=_depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        sanitized = [sanitize_log_value(v, policy=policy, _depth=_depth + 1) for v in value]
        return type(value)(sanitized)
    return value


def redact_structure(
    value: Any,
    policy: RedactionPolicy,
    counts: dict[str, int],
) -> None:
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


def _mapping(value: Any) -> Mapping[str, Any] | None:
    return value if isinstance(value, Mapping) else None


def _normalize_mode(value: Any) -> str:
    mode = str(value or "mask").strip().lower()
    return mode if mode in MODES else "mask"


def _normalize_entities(raw: Any, *, new_shape: bool) -> dict[str, bool]:
    defaults = dict(_DEFAULT_ENTITY_FLAGS) if new_shape else {k: False for k in _DEFAULT_ENTITY_FLAGS}
    if not isinstance(raw, Mapping):
        return defaults
    for key, value in raw.items():
        canonical = _ENTITY_ALIASES.get(str(key).strip().lower())
        if canonical and isinstance(value, bool):
            defaults[canonical] = value
    return defaults


def _bool_setting(settings: Mapping[str, Any], key: str, alt_key: str, *, default: bool) -> bool:
    value = settings.get(key)
    if not isinstance(value, bool):
        value = settings.get(alt_key)
    return value if isinstance(value, bool) else default


def _normalize_rules(
    raw_categories: Any,
    entities: Mapping[str, bool],
    *,
    new_shape: bool,
    has_categories: bool,
    explicit_entities: bool,
) -> tuple[RedactionRule, ...]:
    rules: list[RedactionRule] = []
    names: set[str] = set()

    if explicit_entities and isinstance(entities, Mapping):
        for entity, enabled in entities.items():
            if not enabled:
                continue
            patterns = _KNOWN_PATTERNS.get(entity)
            if not patterns:
                continue
            canonical = _ENTITY_ALIASES.get(entity, entity)
            if canonical.casefold() in names:
                continue
            names.add(canonical.casefold())
            rules.append(RedactionRule(name=entity, patterns=patterns))

    if not isinstance(raw_categories, (list, tuple)):
        if has_categories:
            return ()
        return tuple(rules[:MAX_CATEGORIES]) if explicit_entities else ()

    for item in raw_categories:
        if isinstance(item, str):
            name = item.strip()
            rule = _rule_for_name(
                name, enabled=True, pattern=None, terms=(), entities=entities, new_shape=new_shape or explicit_entities
            )
            if rule is None or rule.name.casefold() in names:
                continue
            names.add(rule.name.casefold())
            rules.append(rule)
            if len(rules) >= MAX_CATEGORIES:
                break
            continue

        if not isinstance(item, Mapping):
            continue
        enabled_flag = item.get("enabled")
        if not isinstance(enabled_flag, bool):
            enabled_flag = item.get("Enabled")
        if enabled_flag is False:
            continue
        name = str(item.get("name") or item.get("Name") or "").strip()
        raw_terms = item.get("terms")
        if not isinstance(raw_terms, (list, tuple)):
            raw_terms = item.get("Terms")
        terms = tuple(
            sorted(
                {
                    str(term).strip()
                    for term in (raw_terms if isinstance(raw_terms, (list, tuple)) else [])
                    if str(term).strip()
                },
                key=len,
                reverse=True,
            )
        )
        raw_pattern = item.get("pattern") if "pattern" in item else item.get("Pattern")
        rule = _rule_for_name(
            name,
            enabled=True,
            pattern=raw_pattern,
            terms=terms,
            entities=entities,
            new_shape=new_shape or explicit_entities,
        )
        if rule is None or rule.name.casefold() in names:
            continue
        names.add(rule.name.casefold())
        rules.append(rule)
        if len(rules) >= MAX_CATEGORIES:
            break

    return tuple(rules[:MAX_CATEGORIES])


def _rule_for_name(
    name: str,
    *,
    enabled: bool,
    pattern: Any,
    terms: tuple[str, ...],
    entities: Mapping[str, bool] | None = None,
    new_shape: bool = False,
) -> RedactionRule | None:
    if not enabled or not name or len(name) > MAX_NAME_LENGTH:
        return None

    canonical = _ENTITY_ALIASES.get(name.strip().lower(), name.strip().lower())
    if new_shape and entities is not None and canonical in entities and entities.get(canonical) is False:
        return None

    patterns: list[re.Pattern[str]] = []
    known = _KNOWN_PATTERNS.get(canonical) or _KNOWN_PATTERNS.get(name.strip().lower())
    if known:
        patterns.extend(known)

    compiled = _compile_pattern(pattern)
    if compiled is not None:
        patterns.append(compiled)
    for term in terms:
        patterns.append(_literal_pattern(term))
    if not patterns:
        return None
    return RedactionRule(
        name=name.strip(),
        patterns=tuple(patterns),
        validator=_VALIDATORS.get(canonical),
    )


# shortcut: a nested-quantifier heuristic blocks the common ReDoS shapes; a full
# regex complexity analysis is only needed if tenant patterns become untrusted input.
def _has_nested_quantifier(pattern: str) -> bool:
    for end, token in enumerate(pattern):
        if token != ")" or not _quantifier_starts_at(pattern, end + 1):
            continue
        start = pattern.rfind("(", 0, end)
        if start == -1:
            continue
        body = pattern[start:end]
        if "*" in body or "+" in body:
            return True
    return False


def _quantifier_starts_at(pattern: str, index: int) -> bool:
    while index < len(pattern) and pattern[index].isspace():
        index += 1
    return index < len(pattern) and pattern[index] in "*+{?"


def _compile_pattern(raw_pattern: Any) -> re.Pattern[str] | None:
    if not isinstance(raw_pattern, str):
        return None
    pattern = raw_pattern.strip()
    if not pattern or len(pattern) > MAX_PATTERN_LENGTH:
        return None
    if _has_nested_quantifier(pattern):
        return None
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error:
        return None


@lru_cache(maxsize=1024)
def _literal_pattern(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)


def _marker(category: str, match: re.Match[str], *, speech: bool, mode: str) -> str:
    if speech:
        return f" redacted {category} "
    value = match.group(0)
    if mode == "remove":
        return ""
    if mode == "partial_mask":
        digits = re.sub(r"\D", "", value)
        tail = digits[-4:] if len(digits) >= 4 else value[-2:]
        return f"[REDACTED:{category}:***{tail}]"
    return f"[REDACTED:{category}]"


def _substitute(
    pattern: re.Pattern[str],
    category: str,
    text: str,
    counts: dict[str, int],
    *,
    speech: bool = False,
    mode: str = "mask",
    validator: Callable[[str], bool] | None = None,
) -> str:
    def replace(match: re.Match[str]) -> str:
        if validator is not None and not validator(match.group(0)):
            return match.group(0)
        counts[category] = counts.get(category, 0) + 1
        return _marker(category, match, speech=speech, mode=mode)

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


# Mandatory log policy: always-on common secret/PII patterns, independent of agent config.
_MANDATORY_LOG_POLICY = RedactionPolicy(
    transcript_enabled=True,
    recording_enabled=False,
    mode="mask",
    rules=_normalize_rules(
        ["email", "phone", "credit_card", "ssn", "iban", "aadhaar", "pan", "password", "otp", "api_key", "access_token"],
        {k: False for k in _DEFAULT_ENTITY_FLAGS},
        new_shape=False,
        has_categories=True,
        explicit_entities=False,
    ),
    entity_flags={k: False for k in _DEFAULT_ENTITY_FLAGS},
    source="log",
)
