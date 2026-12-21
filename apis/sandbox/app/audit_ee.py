import re


_SECRET_PATTERNS = [
    re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"(?i)\bAccountKey\s*=\s*[A-Za-z0-9+/=]{16,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key)\b\s*[=:]\s*['\"]?[^\s'\"]{6,}"),
]


def redact(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def outcome_of(result: dict) -> str:
    if result.get("error"):
        return "error"
    if result.get("timed_out"):
        return "timeout"
    if result.get("oom_killed"):
        return "oom"
    if result.get("output_limit_hit"):
        return "output_limit"
    return "success" if result.get("exit_code") == 0 else "error"


class AuditLog:
    def __init__(self, code_limit: int) -> None:
        self._code_limit = code_limit

    def build_entry(self, *, context: dict, sandbox_id: str, code: str, result: dict) -> dict:
        redacted_code = redact(code)
        return {
            "conversation_id": context.get("conversation_id"),
            "sandbox_id": sandbox_id,
            "code": redacted_code[: self._code_limit],
            "code_truncated": len(redacted_code) > self._code_limit,
            "outcome": outcome_of(result),
            **result,
        }
