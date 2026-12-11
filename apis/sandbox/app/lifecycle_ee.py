import asyncio
import logging
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field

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
TIMEOUT_EXIT_CODE = 137
DEPARTED_MEMORY = 256
RUNTIME_NOISE = re.compile(r"^waiting on pid \d+:.*\n?", re.MULTILINE)
BOOTSTRAP_FRAME = re.compile(
    r'^  File "<frozen runpy>", line \d+, in \w+\n|(?<=^Traceback \(most recent call last\):\n)  File "<string>", line 1, in <module>\n',
    re.MULTILINE,
)


def clean_stderr(stderr: str) -> str:
    return BOOTSTRAP_FRAME.sub("", RUNTIME_NOISE.sub("", stderr))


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
        self._departed: OrderedDict[str, str] = OrderedDict()
        self._create_lock = asyncio.Lock()
        self.swept = False
        self.counters = dict.fromkeys(
            ("creates", "execs", "timeouts", "oom_kills", "reaped", "orphans_removed", "errors"), 0
        )

    async def create(self, session_key: str, context: dict) -> tuple[Session, bool]:
        async with self._create_lock:
            existing = self.sessions.get(session_key)
            if existing is not None:
                existing.last_used = self._clock()
                return existing, False
            await self._make_room(context)
            container_id = await self._runtime.create(session_key)
            now = self._clock()
            session = Session(session_key, container_id, now, now, context, previous_end=self._departed.pop(session_key, None))
            self.sessions[session_key] = session
        self.counters["creates"] += 1
        self._log("created", session)
        return session, True

    async def _make_room(self, context: dict) -> None:
        user_id = context.get("user_id")
        own = [item for item in self.sessions.values() if item.context.get("user_id") == user_id]
        if len(own) >= self._settings.max_per_user:
            idle = sorted((item for item in own if not item.lock.locked()), key=lambda item: item.last_used)
            if not idle:
                raise UserSandboxBusy("this user already has a sandbox running code")
            async with idle[0].lock:
                if self.sessions.get(idle[0].session_key) is idle[0]:
                    await self._drop(idle[0], "replaced")
        if len(self.sessions) >= self._settings.max_live:
            raise SandboxLimitReached(f"{self._settings.max_live} sandboxes are already running")

    async def exec(self, session_key: str, code: str, timeout_s: int) -> ExecReport:
        session = self._get(session_key)
        report: ExecReport | None = None
        error: str | None = None
        try:
            async with session.lock:
                self._ensure_current(session)
                session.last_used = self._clock()
                report = await self._run(session, code, timeout_s)
                session.last_used = self._clock()
        except SandboxError as exc:
            error = exc.code
            raise
        finally:
            await self._record_audit(session, code, report, error)
        return report

    async def write_file(self, session_key: str, path: str, data: bytes) -> None:
        session = self._get(session_key)
        async with session.lock:
            self._ensure_current(session)
            session.last_used = self._clock()
            await self._within_file_timeout(session, self._runtime.write_file(session.container_id, path, data))

    async def read_file(self, session_key: str, path: str, max_bytes: int) -> bytes:
        session = self._get(session_key)
        async with session.lock:
            self._ensure_current(session)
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

    def _ensure_current(self, session: Session) -> None:
        if self.sessions.get(session.session_key) is not session:
            raise NoSuchSandbox("the sandbox was removed")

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
            self._departed[session.session_key] = reason
            while len(self._departed) > DEPARTED_MEMORY:
                self._departed.popitem(last=False)
        try:
            await self._runtime.remove(session.container_id)
        except SandboxUnavailable:
            self.counters["errors"] += 1
            logger.exception("remove failed", extra={"event": "remove_failed", "session": short(session.session_key)})
        self._log(reason, session)

    async def _record_audit(self, session: Session, code: str, report: ExecReport | None, error: str | None) -> None:
        result: dict = {"error": error}
        if report is not None:
            result.update(
                exit_code=report.exit_code,
                timed_out=report.timed_out,
                oom_killed=report.oom_killed,
                duration_ms=report.duration_ms,
                files=[file["path"] for file in report.files],
                workspace_reset=report.workspace_reset,
                output_limit_hit=report.output_limit_hit,
                stdout=report.stdout,
                stderr=report.stderr,
            )
        await self._audit.record(
            self._audit.build_entry(context=session.context, sandbox_id=session.container_id[:12], code=code, result=result)
        )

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
