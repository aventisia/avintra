# Shared helpers for turning exceptions into user-friendly messages.
from __future__ import annotations

import re


def friendly_error(e: Exception) -> str:
    """Extract a concise, user-friendly message from an exception.

    Prefers a structured `message` when available (e.g. LiteLLM/OpenAI
    exceptions) and falls back to the exception's string form. Avoids leaking
    full stack traces / internal object dumps to the client.
    """
    message = getattr(e, "message", None) or str(e)
    message = str(message).strip()
    if not message:
        return "The provider returned an unknown error."
    return message[:2000]


_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(api[_-]?key|x-api-key|authorization|token|secret)[\"']?\s*[:=]\s*[\"']?(bearer\s+)?[^\s\"',}]+"),
    re.compile(r"(?i)\bbearer\s+\S+"),
    re.compile(r"\bsk[-_]\S+"),
    re.compile(r"\b[A-Za-z0-9_\-]{24,}\b"),
)

SHORT_REASON_MAX_CHARS = 200


def short_provider_reason(e: Exception) -> str:
    """A one-line provider error with key-like text removed, safe to show to an end user."""
    reason = " ".join(friendly_error(e).split())
    for pattern in _SECRET_PATTERNS:
        reason = pattern.sub("[hidden]", reason)
    if len(reason) > SHORT_REASON_MAX_CHARS:
        reason = reason[: SHORT_REASON_MAX_CHARS - 1].rstrip() + "…"
    return reason
