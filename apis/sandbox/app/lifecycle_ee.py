import asyncio
import json
import logging
import re
import secrets
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field, replace

from app.audit_ee import AuditLog
from app.capacity_ee import BUSY, RunQueue, UsageLimits, host_available_memory
from app.config import Settings
from app.docker_runtime_ee import SANDBOX_MEMORY_BYTES, TIMEOUT_EXIT_CODE, DockerRuntime, ExecOutput
from app.errors_ee import (
    DailyTimeReached,
    NoSuchSandbox,
    RunsPerMinuteReached,
    SandboxError,
    SandboxLimitReached,
    SandboxStillWaiting,
    SandboxUnavailable,
    UserSandboxBusy,
    WorkspaceRunsReached,
)
from app.metrics_ee import Histogram, render

logger = logging.getLogger("sandbox.lifecycle")

SESSION_KEY_PATTERN = re.compile(r"^[0-9a-f]{64}$")
REAP_INTERVAL_S = 30
SUMMARY_INTERVAL_S = 60
WALL_GRACE_S = 10
FILE_TIMEOUT_S = 60
WIPE_TIMEOUT_S = 20
DEPARTED_MEMORY = 256
KEPT_MEMORY = 1024
ADMISSION_POLL_S = 0.5
AUTOMATION_WAIT_SLICE_S = 3.0
# IMPORTANT NOTE: between the sandbox calls of one turn LLM Pipeline downloads and uploads chat files, each with a 60 s
# timeout; removing a sandbox to make room any sooner than that can lose the files a run just made.
EVICT_MIN_IDLE_S = 90
REFUSALS = (
    "max_live",
    "memory",
    "max_running",
    UserSandboxBusy.code,
    RunsPerMinuteReached.code,
    WorkspaceRunsReached.code,
    DailyTimeReached.code,
    "automation_busy",
    "automation_daily_seconds",
)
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
    keeps_variables: bool = False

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
    variables_lost: bool = False
    result_json: str | None = None
    script_error: str | None = None


def read_outcome(outcome: bytes, max_result_bytes: int) -> tuple[str | None, str | None]:
    """The Result and the script error from what the sandbox wrote, which the script itself could have written."""
    try:
        written = json.loads(outcome)
        if "error" in written:
            return None, str(written["error"]).encode("utf-8", "replace").decode()
        result = json.dumps(written["result"], ensure_ascii=False, allow_nan=False)
        size = len(result.encode("utf-8"))
    except (ValueError, KeyError, TypeError, RecursionError):
        return None, "The Result could not be read."
    if size > max_result_bytes:
        return None, f"The Result is over the {max_result_bytes // 1024} KB limit."
    return result, None


def short(session_key: str) -> str:
    return session_key[:12]


class SandboxManager:
    def __init__(
        self,
        settings: Settings,
        runtime: DockerRuntime,
        audit: AuditLog,
        clock=time.time,
        monotonic=time.monotonic,
        available_memory=None,
    ) -> None:
        self._settings = settings
        self._runtime = runtime
        self._audit = audit
        self._clock = clock
        self._monotonic = monotonic
        self.sessions: dict[str, Session] = {}
        self._departed: OrderedDict[tuple[str, str | None], str] = OrderedDict()
        self._kept: OrderedDict[tuple[str, str | None], None] = OrderedDict()
        self._create_lock = asyncio.Lock()
        self._admission = asyncio.Lock()
        self._admission_waiting = 0
        # IMPORTANT NOTE: /proc/meminfo describes this machine, so it says nothing about a Docker host reached over TCP.
        remote_docker = settings.docker_host.startswith("tcp://")
        self._available_memory = available_memory or ((lambda: None) if remote_docker else host_available_memory)
        self._queue = RunQueue(settings.max_running, settings.workspace_max_running)
        self._limits = UsageLimits(settings.runs_per_minute, settings.workspace_daily_seconds, clock)
        self._automation_queue = RunQueue(settings.automation_max_running, settings.automation_workspace_max_running)
        self._automation_limits = UsageLimits(
            settings.runs_per_minute, settings.automation_workspace_daily_seconds, clock, "automation code"
        )
        self.swept = False
        self.counters = dict.fromkeys(
            ("creates", "execs", "timeouts", "oom_kills", "reaped", "evictions", "orphans_removed", "errors"), 0
        )
        self.refusals: Counter[str] = Counter(dict.fromkeys(REFUSALS, 0))
        self._queue_wait = Histogram()
        self._first_run_wait = Histogram()

    async def create(self, session_key: str, context: dict, *, fresh: bool = False) -> tuple[Session, bool]:
        """The person's sandbox for this chat; ``fresh`` also clears the working files of one that exists."""
        try:
            return await self._create(session_key, context, fresh)
        except SandboxLimitReached as refused:
            self.refusals[refused.limit] += 1
            raise

    async def _create(self, session_key: str, context: dict, fresh: bool) -> tuple[Session, bool]:
        async with self._create_lock:
            reused = await self._reuse(session_key, context, fresh)
        if reused:
            return reused
        self._limits.check(session_key, context.get("tenant_id"))
        return await self._admit(session_key, context, fresh)

    async def _admit(self, session_key: str, context: dict, fresh: bool) -> tuple[Session, bool]:
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = started + self._settings.queue_wait_s
        self._admission_waiting += 1
        waiting = True
        removed_for_memory = False
        try:
            # IMPORTANT NOTE: containers start one at a time under this lock, so the wait limit is applied only while
            # there is no room; a limit on the lock itself would refuse people arriving together on an empty server.
            async with self._admission:
                while True:
                    async with self._create_lock:
                        reused = await self._reuse(session_key, context, fresh)
                        if reused:
                            return reused
                        while len(self.sessions) >= self._settings.max_live and await self._evict_one():
                            pass
                        # IMPORTANT NOTE: an idle sandbox holds far less than a new one may use, so removing until the
                        # host has enough can empty the server and still refuse; one removal for memory per request.
                        if not self._has_memory() and not removed_for_memory:
                            removed_for_memory = await self._evict_one()
                        if len(self.sessions) < self._settings.max_live and self._has_memory():
                            waiting = False
                            self._admission_waiting -= 1
                            session = await self._start(session_key, context)
                            break
                    if loop.time() >= deadline:
                        raise self._busy()
                    await asyncio.sleep(min(ADMISSION_POLL_S, deadline - loop.time()))
        finally:
            if waiting:
                self._admission_waiting -= 1
        self._first_run_wait.observe(loop.time() - started)
        self.counters["creates"] += 1
        self._log("created", session)
        return session, True

    async def _reuse(self, session_key: str, context: dict, fresh: bool) -> tuple[Session, bool] | None:
        existing = self.sessions.get(session_key)
        if existing is None:
            return None
        if not fresh and existing.conversation_id == context.get("conversation_id"):
            existing.last_used = self._clock()
            return existing, False
        if await self._hand_over(existing, context):
            return existing, True
        return None

    async def _start(self, session_key: str, context: dict) -> Session:
        container_id = await self._runtime.create(session_key)
        now = self._clock()
        previous_end = self._departed.pop((session_key, context.get("conversation_id")), None)
        session = Session(session_key, container_id, now, now, context, previous_end=previous_end)
        self.sessions[session_key] = session
        return session

    async def _evict_one(self) -> bool:
        idle_since = self._clock() - EVICT_MIN_IDLE_S
        idle = [s for s in self.sessions.values() if not s.lock.locked() and s.last_used <= idle_since]
        if not idle:
            return False
        victim = min(idle, key=lambda session: session.last_used)
        async with victim.lock:
            await self._drop(victim, "evicted")
        self.counters["evictions"] += 1
        return True

    def _busy(self) -> SandboxLimitReached:
        return SandboxLimitReached(BUSY, "max_live" if len(self.sessions) >= self._settings.max_live else "memory")

    def _has_memory(self) -> bool:
        available = self._available_memory()
        reserve = self._settings.memory_reserve_mb * 1024 * 1024
        return available is None or available - reserve >= SANDBOX_MEMORY_BYTES

    async def _hand_over(self, session: Session, context: dict) -> bool:
        if session.lock.locked():
            raise UserSandboxBusy("this user already has a sandbox running code")
        self._limits.check(session.session_key, context.get("tenant_id"))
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
            if session.conversation_id != context.get("conversation_id"):
                self._remember_departure(session, "switched")
            session.context = context
            session.keeps_variables = False
            session.workspace_id = new_workspace_id()
            session.run_number = 0
            session.previous_end = self._departed.pop((session.session_key, session.conversation_id), None)
            session.last_used = self._clock()
        self._log("switched", session)
        return True

    async def exec(
        self, session_key: str, workspace_id: str, code: str, timeout_s: int, keep_variables: bool | None = None
    ) -> ExecReport:
        """``keep_variables`` True runs in the chat's kept interpreter, False discards it first and runs in a new
        process, and None runs in a new process and leaves it alone."""
        try:
            return await self._exec(session_key, workspace_id, code, timeout_s, keep_variables)
        except SandboxLimitReached as refused:
            self.refusals[refused.limit] += 1
            raise

    async def _exec(
        self, session_key: str, workspace_id: str, code: str, timeout_s: int, keep_variables: bool | None
    ) -> ExecReport:
        session = self._get(session_key)
        if session.lock.locked():
            raise UserSandboxBusy("this user already has code running in the sandbox")
        async with session.lock:
            self._ensure_current(session, workspace_id)
            audited_context = session.context
            workspace = audited_context.get("tenant_id")
            self._limits.check(session_key, workspace)
            await self._wait_for_turn(workspace)
            self._limits.record_start(session_key)
            session.last_used = started = self._clock()
            try:
                report = await self._run_keeping_variables(audited_context, session, code, timeout_s, keep_variables)
            finally:
                self._queue.release(workspace)
                self._limits.record_seconds(workspace, self._clock() - started)
            session.last_used = self._clock()
        return report

    async def _run_keeping_variables(
        self, context: dict, session: Session, code: str, timeout_s: int, keep_variables: bool | None
    ) -> ExecReport:
        owner = (session.session_key, session.conversation_id)
        had = await self._runtime.has_variables(session.container_id)
        if keep_variables is False and had:
            await self._runtime.kill_code_processes(session.container_id)
        # IMPORTANT NOTE: a chat stays in _kept until it is told its variables are gone, whatever removed them.
        lost = bool(keep_variables) and not had and owner in self._kept
        try:
            report = await self._audited_run(context, session, code, timeout_s, bool(keep_variables))
        finally:
            session.keeps_variables = (
                session.session_key in self.sessions and await self._runtime.has_variables(session.container_id)
            )
            if session.keeps_variables:
                self._kept[owner] = None
                self._kept.move_to_end(owner)
                while len(self._kept) > KEPT_MEMORY:
                    self._kept.popitem(last=False)
        if keep_variables and not session.keeps_variables:
            lost = True
            self._kept.pop(owner, None)
        return replace(report, variables_lost=lost)

    async def run_once(
        self, context: dict, code: str, timeout_s: int, waited_s: float = 0, inputs_json: str = "{}"
    ) -> tuple[ExecReport, int]:
        """One automation code run in a new offline sandbox, removed when the code ends; also how long this call waited.

        A call waits a few seconds at most and raises SandboxStillWaiting while ``waited_s``, the time the run has
        already waited, leaves more, so that the caller can check the run is still wanted before asking again.
        """
        loop = asyncio.get_running_loop()
        asked = loop.time()
        workspace = context["tenant_id"]
        try:
            await self._take_automation_slot(workspace, waited_s)
        except SandboxStillWaiting:
            raise
        except DailyTimeReached:
            self.refusals["automation_daily_seconds"] += 1
            raise
        except SandboxLimitReached:
            self.refusals["automation_busy"] += 1
            raise
        try:
            waited_ms = int((loop.time() - asked) * 1000)
            # IMPORTANT NOTE: this session is never put in self.sessions, so chat cannot reuse, count or evict it.
            session_key = secrets.token_hex(32)
            now = self._clock()
            session = Session(session_key, await self._runtime.create(session_key, offline=True), now, now, context)
            try:
                return await self._audited_run(context, session, code, timeout_s, inputs_json=inputs_json), waited_ms
            finally:
                self._automation_limits.record_seconds(workspace, self._clock() - now)
                await self._drop(session, "finished", announced=True)
        finally:
            self._automation_queue.release(workspace)

    async def _take_automation_slot(self, workspace: str, waited_s: float) -> None:
        loop = asyncio.get_running_loop()
        asked = loop.time()
        left = max(0.0, self._settings.automation_queue_wait_s - waited_s)
        wait_s = min(left, AUTOMATION_WAIT_SLICE_S)
        self._automation_limits.check_daily(workspace)
        try:
            await self._automation_queue.acquire(workspace, wait_s, since=asked - waited_s)
            try:
                self._automation_limits.check_daily(workspace)
                while not self._has_memory():
                    if loop.time() >= asked + wait_s:
                        raise SandboxLimitReached(BUSY, "memory")
                    await asyncio.sleep(min(ADMISSION_POLL_S, asked + wait_s - loop.time()))
            except BaseException:
                self._automation_queue.release(workspace)
                raise
        except DailyTimeReached:
            raise
        except SandboxLimitReached:
            if left > wait_s:
                raise SandboxStillWaiting(BUSY) from None
            raise SandboxLimitReached(BUSY, "max_running") from None

    async def _audited_run(
        self,
        context: dict,
        session: Session,
        code: str,
        timeout_s: int,
        keep: bool = False,
        inputs_json: str | None = None,
    ) -> ExecReport:
        try:
            report = await self._run(session, code, timeout_s, keep, inputs_json)
        except SandboxError as exc:
            exc.audit_entry = self._failed_run_entry(context, session, code, exc)
            raise
        except Exception as exc:
            logger.exception("exec failed", extra={"event": "exec_failed", "sandbox_id": session.container_id[:12]})
            error = SandboxUnavailable("the sandbox failed while running the code")
            error.audit_entry = self._failed_run_entry(context, session, code, error)
            raise error from exc
        result = self._audit_result(report)
        if inputs_json is not None:
            # IMPORTANT NOTE: a script can name a file after an input value, which the audit must not hold.
            result["files"] = []
        entry = self._audit.build_entry(
            context=context, sandbox_id=session.container_id[:12], code=code, result=result
        )
        return replace(report, audit_entry=entry)

    async def write_file(self, session_key: str, workspace_id: str, path: str, data: bytes) -> None:
        session = self._get(session_key)
        async with session.lock:
            self._ensure_current(session, workspace_id)
            session.last_used = self._clock()
            await self._within_file_timeout(session, self._runtime.write_file(session.container_id, path, data))
            session.last_used = self._clock()

    async def read_file(self, session_key: str, workspace_id: str, path: str, max_bytes: int) -> bytes:
        session = self._get(session_key)
        async with session.lock:
            self._ensure_current(session, workspace_id)
            session.last_used = self._clock()
            data = await self._within_file_timeout(session, self._runtime.read_file(session.container_id, path, max_bytes))
            session.last_used = self._clock()
            return data

    async def destroy(self, session_key: str, workspace_id: str | None = None) -> bool:
        """With a ``workspace_id``, only that workspace's sandbox: one since taken over by another chat stays."""
        session = self.sessions.get(session_key)
        if session is None:
            return False
        async with session.lock:
            if self.sessions.get(session_key) is not session or workspace_id not in (None, session.workspace_id):
                return False
            await self._drop(session, "destroyed", announced=True)
        return True

    async def reap_once(self) -> None:
        now = self._clock()
        for session in list(self.sessions.values()):
            ttl = self._settings.idle_ttl_s
            if session.keeps_variables:
                ttl = max(ttl, self._settings.kept_idle_ttl_s)
            idle = now - session.last_used > ttl
            old = now - session.created_at > self._settings.max_lifetime_s
            if (idle or old) and not session.lock.locked():
                async with session.lock:
                    if self.sessions.get(session.session_key) is session:
                        await self._drop(session, "reaped")
                        self.counters["reaped"] += 1

    async def _wait_for_turn(self, workspace: str) -> None:
        loop = asyncio.get_running_loop()
        started = loop.time()
        try:
            await self._queue.acquire(workspace, self._settings.queue_wait_s)
        finally:
            self._queue_wait.observe(loop.time() - started)

    def metrics(self) -> str:
        return render(
            gauges={
                "live": len(self.sessions),
                "idle": sum(not session.lock.locked() for session in self.sessions.values()),
                "runs_running": self._queue.running,
                "runs_waiting": self._queue.waiting + self._admission_waiting,
                "automation_runs_running": self._automation_queue.running,
                "automation_runs_waiting": self._automation_queue.waiting,
            },
            counters=self.counters,
            refusals=self.refusals,
            histograms={"queue_wait_seconds": self._queue_wait, "first_run_wait_seconds": self._first_run_wait},
        )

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
                self._limits.prune()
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

    async def _run(
        self, session: Session, code: str, timeout_s: int, keep: bool, inputs_json: str | None
    ) -> ExecReport:
        session.run_number += 1
        started = self._monotonic()
        output: ExecOutput | None = None
        try:
            async with asyncio.timeout(timeout_s + WALL_GRACE_S):
                extra = {} if inputs_json is None else {"inputs_json": inputs_json}
                output = await self._runtime.run_python(
                    session.container_id, code, timeout_s, session.run_number, keep=keep, **extra
                )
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
        result_json = script_error = None
        if output.outcome is not None and not killed:
            result_json, script_error = read_outcome(output.outcome, self._settings.max_result_bytes)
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
            result_json=result_json,
            script_error=script_error,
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
