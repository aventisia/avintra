"""Mandatory pattern-based log sanitization.

Logs cannot be sent to the AI detector without leaking the same data, so this
module is the only place that keeps built-in key names and patterns.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from .policy import redaction_marker

LOG_SENSITIVE_KEYS = frozenset(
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

LOG_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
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
        re.compile(
            r"(?i)\b(?:sk[-_][A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z\-_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})(?![A-Za-z0-9])"
        ),
        re.compile(r"(?i)(?<=Illegal header value )b?(['\"]).*?\1"),
    ),
    "access_token": (re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*\b", re.IGNORECASE),),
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

_LOG_SECRET_PATTERN = re.compile(
    r"(?i)\b("
    + "|".join(re.escape(key) for key in sorted(LOG_SENSITIVE_KEYS))
    + r")\b\s*[:=]\s*([^\s,;\"']+)"
)


def sanitize_log_text(text: str) -> str:
    """Redact common secrets/PII from log text. Always on."""
    if not text:
        return text
    redacted = text
    for category, patterns in LOG_PATTERNS.items():
        validator = _VALIDATORS.get(category)
        for pattern in patterns:
            redacted = _substitute(pattern, category, redacted, validator=validator)
    return _LOG_SECRET_PATTERN.sub(r"\1=[REDACTED]", redacted)


def sanitize_log_value(value: Any, *, _depth: int = 0) -> Any:
    if _depth > 6:
        return "[REDACTED]"
    if isinstance(value, str):
        return sanitize_log_text(value)
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for k, v in value.items():
            key = str(k)
            if key.strip().lower().replace("-", "_") in LOG_SENSITIVE_KEYS:
                out[key] = "[REDACTED]"
            else:
                out[key] = sanitize_log_value(v, _depth=_depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        sanitized = [sanitize_log_value(v, _depth=_depth + 1) for v in value]
        return type(value)(sanitized)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, bytes):
        return sanitize_log_text(value.decode("utf-8", "replace"))
    try:
        return sanitize_log_text(str(value))
    except Exception:
        return "[REDACTED]"


def _substitute(
    pattern: re.Pattern[str],
    category: str,
    text: str,
    *,
    validator: Callable[[str], bool] | None = None,
) -> str:
    def replace(match: re.Match[str]) -> str:
        if validator is not None and not validator(match.group(0)):
            return match.group(0)
        return redaction_marker(category, match.group(0), mode="mask")

    return pattern.sub(replace, text)
