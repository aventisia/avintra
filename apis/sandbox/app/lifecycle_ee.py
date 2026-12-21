import asyncio
import logging
import re
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, field, replace

from app.audit_ee import AuditLog
from app.config import Settings
from app.docker_runtime_ee import DockerRuntime, ExecOutput
from app.errors_ee import NoSuchSandbox, SandboxError, SandboxLimitReached, SandboxUnavailable, UserSandboxBusy

logger = logging.getLogger("sandbox.lifecycle")

SESSION_KEY_PATTERN = re.compile(r"^[0-9a-f]{64}$")
REAP_INTERVAL_S = 30
SUMMARY_INTERVAL_S = 60
WALL_GRACE_S = 10
FILE_TIMEOUT_S = 60
WIPE_TIMEOUT_S = 20
TIMEOUT_EXIT_CODE = 137
DEPARTED_MEMORY = 256
RUNTIME_NOISE = re.compile(r"^waiting on pid \d+:.*\n?", re.MULTILINE)
BOOTSTRAP_FRAME = re.compile(
    r'^  File "<frozen runpy>", line \d+, in \w+\n|(?<=^Traceback \(most recent call last\):\n)  File "<string>", line 1, in <module>\n',
    re.MULTILINE,
)


def clean_stderr(stderr: str) -> str:
    return BOOTSTRAP_FRAME.sub("", RUNTIME_NOISE.sub("", stderr))


def new_workspace_id() -> str:
    return secrets.token_hex(16)


@dataclass
class Session:
    session_key: str
    container_id: str
    created_at: float
    last_used: float
    context: dict
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    run_number: int = 0
    previous_end: str | None = None
    workspace_id: str = field(default_factory=new_workspace_id)

    @property
    def conversation_id(self) -> str | None:
        return self.context.get("conversation_id")


@dataclass(frozen=True)
class ExecReport:
    stdout: str
    stderr: str
    exit_code: int | None
    timed_out: bool
    oom_killed: bool
    stdout_truncated: bool
    stderr_truncated: bool
    duration_ms: int
    files: list[dict]
    workspace_reset: bool
    output_limit_hit: bool = False
    audit_entry: dict | None = None


def short(session_key: str) -> str:
    return session_key[:12]


class SandboxManager:
    def __init__(self, settings: Settings, runtime: DockerRuntime, audit: AuditLog, clock=time.time, monotonic=time.monotonic) -> None:
        self._settings = settings
        self._runtime = runtime
        self._audit = audit
        self._clock = clock
        self._monotonic = monotonic
        self.sessions: dict[str, Session] = {}
        self._departed: OrderedDict[tuple[str, str | None], str] = OrderedDict()
        self._create_lock = asyncio.Lock()
        self.swept = False
        self.counters = dict.fromkeys(
            ("creates", "execs", "timeouts", "oom_kills", "reaped", "orphans_removed", "errors"), 0
        )

    async def create(self, session_key: str, context: dict) -> tuple[Session, bool]:
        async with self._create_lock:
            existing = self.sessions.get(session_key)
            if existing is not None:
                if existing.conversation_id == context.get("conversation_id"):
                    existing.last_used = self._clock()
                    return existing, False
                if await self._hand_over(existing, context):
                    return existing, True
            self._make_room()
            container_id = await self._runtime.create(session_key)
            now = self._clock()
            previous_end = self._departed.pop((session_key, context.get("conversation_id")), None)
            session = Session(session_key, container_id, now, now, context, previous_end=previous_end)
            self.sessions[session_key] = session
        self.counters["creates"] += 1
        self._log("created", session)
        return session, True

    def _make_room(self) -> None:
        if len(self.sessions) >= self._settings.max_live:
            raise SandboxLimitReached(f"{self._settings.max_live} sandboxes are already running")

    async def _hand_over(self, session: Session, context: dict) -> bool:
        if session.lock.locked():
            raise UserSandboxBusy("this user already has a sandbox running code")
        async with session.lock:
            if self.sessions.get(session.session_key) is not session:
                return False
            try:
                async with asyncio.timeout(WIPE_TIMEOUT_S):
                    await self._runtime.clear_workspace(session.container_id)
            except (SandboxUnavailable, TimeoutError):
                self.counters["errors"] += 1
                await self._drop(session, "switched")
                return False
            self._remember_departure(session, "switched")
            session.context = context
            session.workspace_id = new_workspace_id()
            session.run_number = 0
            session.previous_end = self._departed.pop((session.session_key, session.conversation_id), None)
            session.last_used = self._clock()
        self._log("switched", session)
        return True

    async def exec(self, session_key: str, workspace_id: str, code: str, timeout_s: int) -> ExecReport:
        session = self._get(session_key)
        if session.lock.locked():
            raise UserSandboxBusy("this user already has code running in the sandbox")
        async with session.lock:
            self._ensure_current(session, workspace_id)
            audited_context = session.context
            session.last_used = self._clock()
            try:
                report = await self._run(session, code, timeout_s)
            except SandboxError as exc:
                exc.audit_entry = self._failed_run_entry(audited_context, session, code, exc)
                raise
            except Exception as exc:
                logger.exception("exec failed", extra={"event": "exec_failed", "sandbox_id": session.container_id[:12]})
                error = SandboxUnavailable("the sandbox failed while running the code")
                error.audit_entry = self._failed_run_entry(audited_context, session, code, error)
                raise error from exc
            session.last_used = self._clock()
        entry = self._audit.build_entry(
            context=audited_context,
            sandbox_id=session.container_id[:12],
            code=code,
            result=self._audit_result(report),
        )
        return replace(report, audit_entry=entry)

    async def write_file(self, session_key: str, workspace_id: str, path: str, data: bytes) -> None:
        session = self._get(session_key)
        async with session.lock:
            self._ensure_current(session, workspace_id)
            session.last_used = self._clock()
            await self._within_file_timeout(session, self._runtime.write_file(session.container_id, path, data))

    async def read_file(self, session_key: str, workspace_id: str, path: str, max_bytes: int) -> bytes:
        session = self._get(session_key)
        async with session.lock:
            self._ensure_current(session, workspace_id)
            session.last_used = self._clock()
            return await self._within_file_timeout(session, self._runtime.read_file(session.container_id, path, max_bytes))

    async def destroy(self, session_key: str) -> bool:
        session = self.sessions.get(session_key)
        if session is None:
            return False
        async with session.lock:
            await self._drop(session, "destroyed", announced=True)
        return True

    async def reap_once(self) -> None:
        now = self._clock()
        for session in list(self.sessions.values()):
            idle = now - session.last_used > self._settings.idle_ttl_s
            old = now - session.created_at > self._settings.max_lifetime_s
            if (idle or old) and not session.lock.locked():
                async with session.lock:
                    if self.sessions.get(session.session_key) is session:
                        await self._drop(session, "reaped")
                        self.counters["reaped"] += 1

    async def startup_sweep(self) -> None:
        for info in await self._runtime.list_sandboxes():
            await self._runtime.remove(info.container_id)
            self.counters["orphans_removed"] += 1
            logger.info("orphan removed", extra={"event": "orphan_removed", "container": info.container_id[:12]})
        self.swept = True

    async def run_background(self) -> None:
        last_summary = self._clock()
        while True:
            await asyncio.sleep(REAP_INTERVAL_S)
            try:
                if not self.swept:
                    await self.startup_sweep()
                await self.reap_once()
            except Exception:
                self.counters["errors"] += 1
                logger.exception("reap failed", extra={"event": "reap_failed"})
            if self._clock() - last_summary >= SUMMARY_INTERVAL_S:
                last_summary = self._clock()
                logger.info("summary", extra={"event": "summary", "live": len(self.sessions), **self.counters})

    async def _within_file_timeout(self, session: Session, operation):
        try:
            async with asyncio.timeout(FILE_TIMEOUT_S):
                return await operation
        except TimeoutError:
            await self._drop(session, "unresponsive")
            raise SandboxUnavailable("the sandbox did not answer") from None

    def _get(self, session_key: str) -> Session:
        session = self.sessions.get(session_key)
        if session is None:
            raise NoSuchSandbox("no sandbox for this session")
        return session

    def _ensure_current(self, session: Session, workspace_id: str) -> None:
        if self.sessions.get(session.session_key) is not session:
            raise NoSuchSandbox("the sandbox was removed")
        if session.workspace_id != workspace_id:
            raise NoSuchSandbox("the sandbox was cleared for another chat")

    async def _run(self, session: Session, code: str, timeout_s: int) -> ExecReport:
        session.run_number += 1
        started = self._monotonic()
        output: ExecOutput | None = None
        try:
            async with asyncio.timeout(timeout_s + WALL_GRACE_S):
                output = await self._runtime.run_python(session.container_id, code, timeout_s, session.run_number)
        except TimeoutError:
            logger.warning("sandbox did not answer", extra={"event": "wall_timeout", "session": short(session.session_key)})
        except SandboxUnavailable:
            self.counters["errors"] += 1
            if not (await self._runtime.state(session.container_id)).running:
                await self._drop(session, "lost")
            raise
        duration_ms = int((self._monotonic() - started) * 1000)

        if output is None:
            self.counters["timeouts"] += 1
            await self._drop(session, "unresponsive", announced=True)
            return ExecReport("", "The sandbox did not answer and was reset.", None, True, False, False, False, duration_ms, [], True)

        return await self._finish(session, output, timeout_s, duration_ms)

    async def _finish(self, session: Session, output: ExecOutput, timeout_s: int, duration_ms: int) -> ExecReport:
        limit_hit = output.output_limit_hit
        killed = not limit_hit and output.exit_code in (TIMEOUT_EXIT_CODE, None)
        timed_out = killed and duration_ms >= (timeout_s - 1) * 1000
        oom_killed = killed and output.exit_code == TIMEOUT_EXIT_CODE and not timed_out
        reset = False

        files: list[dict] = []
        try:
            if killed:
                state = await self._runtime.state(session.container_id)
                if not state.running:
                    oom_killed = oom_killed or state.oom_killed
                    reset = True
                    await self._drop(session, "died", announced=True)
                else:
                    await self._runtime.kill_code_processes(session.container_id)
            if not reset:
                listed = await self._runtime.list_new_outputs(session.container_id)
                files = [{"path": name, "size_bytes": size} for name, size in listed]
        except SandboxUnavailable:
            self.counters["errors"] += 1
            reset = True
            files = []
            oom_killed = oom_killed or (await self._runtime.state(session.container_id)).oom_killed
            await self._drop(session, "wedged", announced=True)

        self.counters["execs"] += 1
        self.counters["timeouts"] += int(timed_out)
        self.counters["oom_kills"] += int(oom_killed)
        self._log("exec", session, exit_code=output.exit_code, timed_out=timed_out, oom_killed=oom_killed, duration_ms=duration_ms)
        ended_by_signal = output.exit_code is None or output.exit_code >= 128
        stopped_by_runtime = limit_hit or (reset and ended_by_signal and output.exit_code != TIMEOUT_EXIT_CODE)
        return ExecReport(
            stdout=output.stdout.decode("utf-8", "replace"),
            stderr=clean_stderr(output.stderr.decode("utf-8", "replace")),
            exit_code=None if stopped_by_runtime else output.exit_code,
            timed_out=timed_out,
            oom_killed=oom_killed,
            stdout_truncated=output.stdout_truncated,
            stderr_truncated=output.stderr_truncated,
            duration_ms=duration_ms,
            files=files,
            workspace_reset=reset,
            output_limit_hit=limit_hit,
        )

    async def _drop(self, session: Session, reason: str, *, announced: bool = False) -> None:
        self.sessions.pop(session.session_key, None)
        if not announced:
            self._remember_departure(session, reason)
        try:
            await self._runtime.remove(session.container_id)
        except SandboxUnavailable:
            self.counters["errors"] += 1
            logger.exception("remove failed", extra={"event": "remove_failed", "session": short(session.session_key)})
        self._log(reason, session)

    def _remember_departure(self, session: Session, reason: str) -> None:
        owner = (session.session_key, session.conversation_id)
        self._departed[owner] = reason
        self._departed.move_to_end(owner)
        while len(self._departed) > DEPARTED_MEMORY:
            self._departed.popitem(last=False)

    def _failed_run_entry(self, context: dict, session: Session, code: str, error: SandboxError) -> dict:
        return self._audit.build_entry(
            context=context, sandbox_id=session.container_id[:12], code=code, result={"error": error.code}
        )

    @staticmethod
    def _audit_result(report: ExecReport) -> dict:
        return {
            "error": None,
            "exit_code": report.exit_code,
            "timed_out": report.timed_out,
            "oom_killed": report.oom_killed,
            "duration_ms": report.duration_ms,
            "files": [file["path"] for file in report.files],
            "workspace_reset": report.workspace_reset,
            "output_limit_hit": report.output_limit_hit,
        }

    def _log(self, event: str, session: Session, **fields) -> None:
        context = session.context
        logger.info(
            event,
            extra={
                "event": event,
                "session": short(session.session_key),
                "sandbox_id": session.container_id[:12],
                "tenant_id": context.get("tenant_id"),
                "user_id": context.get("user_id"),
                **fields,
            },
        )
