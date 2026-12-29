from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class SandboxError(Exception):
    pass


class SandboxUnavailable(SandboxError):
    pass


class SandboxLimitReached(SandboxError):
    pass


class SandboxUserBusy(SandboxLimitReached):
    pass


class SandboxQuotaReached(SandboxLimitReached):
    """A per-person or per-workspace limit; its message names the limit and is safe to show."""


class PathNotAllowed(SandboxError):
    pass


class FileTooLarge(SandboxError):
    pass


class CodeTooLarge(SandboxError):
    pass


class SandboxGone(SandboxError):
    pass


@dataclass(frozen=True)
class SandboxSpec:
    tenant_id: str
    user_id: str
    conversation_id: str
    fresh: bool = False


@dataclass(frozen=True)
class SandboxRef:
    session_key: str
    workspace_id: str
    created: bool
    previous_end: str | None = None


@dataclass(frozen=True)
class ProducedFile:
    name: str
    size_bytes: int


@dataclass(frozen=True)
class ExecResult:
    stdout: str
    stderr: str
    exit_code: int | None
    timed_out: bool
    oom_killed: bool
    stdout_truncated: bool
    stderr_truncated: bool
    duration_ms: int
    workspace_reset: bool
    files: list[ProducedFile] = field(default_factory=list)
    output_limit_hit: bool = False
    audit_entry: dict | None = None


class SandboxBackend(Protocol):
    async def create(self, spec: SandboxSpec) -> SandboxRef: ...

    async def exec(self, ref: SandboxRef, code: str, timeout_s: int) -> ExecResult: ...

    async def write_file(self, ref: SandboxRef, path: str, data: bytes) -> None: ...

    async def read_file(self, ref: SandboxRef, path: str, max_bytes: int) -> bytes: ...

    async def destroy(self, ref: SandboxRef) -> None: ...
