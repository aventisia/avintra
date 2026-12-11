import asyncio
import hashlib
import json
import logging
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger("sandbox.audit")

_SECRET_PATTERNS = [
    re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key)\b\s*[=:]\s*['\"]?[^\s'\"]{6,}"),
]


def redact(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def code_digest(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, directory: str, code_limit: int) -> None:
        self._directory = Path(directory)
        self._code_limit = code_limit
        self._write_lock = threading.Lock()

    def build_entry(self, *, context: dict, sandbox_id: str, code: str, result: dict) -> dict:
        capped = code[: self._code_limit]
        for stream in ("stdout", "stderr"):
            if stream in result:
                result[stream] = redact(result[stream][: self._code_limit])
        return {
            "ts": datetime.now(timezone.utc).isoformat(),
            "tenant_id": context.get("tenant_id"),
            "user_id": context.get("user_id"),
            "conversation_id": context.get("conversation_id"),
            "sandbox_id": sandbox_id,
            "code_sha256": code_digest(code),
            "code": redact(capped),
            "code_truncated": len(code) > len(capped),
            **result,
        }

    async def record(self, entry: dict) -> None:
        try:
            await asyncio.to_thread(self._append, entry)
        except OSError:
            logger.exception("audit write failed", extra={"event": "audit_write_failed"})

    def _append(self, entry: dict) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._directory / f"audit-{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"
        line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
        with self._write_lock, path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
