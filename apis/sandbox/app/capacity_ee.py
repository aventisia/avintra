"""Who may run code now: the first-come run queue, the per-person and per-workspace limits, and the host's free memory."""

import asyncio
from collections import Counter, deque
from datetime import datetime, timezone

from app.errors_ee import DailyTimeReached, RunsPerMinuteReached, SandboxLimitReached, WorkspaceRunsReached

RATE_WINDOW_S = 60
BUSY = "the sandbox server is busy"


def host_available_memory(path: str = "/proc/meminfo") -> int | None:
    """Bytes the Docker host can still give out, or None where that cannot be read."""
    # IMPORTANT NOTE: /proc/meminfo is not namespaced, so inside the sandbox-api container it reports the Docker host.
    try:
        with open(path, encoding="ascii") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        return None
    return None


def _duration(seconds: int) -> str:
    for size, unit in ((3600, "hour"), (60, "minute"), (1, "second")):
        if seconds % size == 0:
            count = seconds // size
            return f"{count} {unit}{'' if count == 1 else 's'}"


class UsageLimits:
    """Runs per minute for each person and computing time per UTC day for each workspace, lost on restart."""

    def __init__(self, runs_per_minute: int, workspace_daily_seconds: int, clock) -> None:
        self._runs_per_minute = runs_per_minute
        self._daily_seconds = workspace_daily_seconds
        self._clock = clock
        self._starts: dict[str, deque[float]] = {}
        self._used: Counter[str] = Counter()
        self._day = None

    def check(self, person: str, workspace: str) -> None:
        if len(self._recent(person)) >= self._runs_per_minute:
            raise RunsPerMinuteReached(
                f"Limit reached: each person can run code {self._runs_per_minute} times a minute. Try again shortly."
            )
        if self._today()[workspace] >= self._daily_seconds:
            raise DailyTimeReached(
                f"Limit reached: this workspace has used its {_duration(self._daily_seconds)} of code running time "
                "for today. It resets at midnight UTC."
            )

    def record_start(self, person: str) -> None:
        self._starts.setdefault(person, deque()).append(self._clock())

    def record_seconds(self, workspace: str, seconds: float) -> None:
        self._today()[workspace] += seconds

    def prune(self) -> None:
        for person in list(self._starts):
            if not self._recent(person):
                del self._starts[person]

    def _recent(self, person: str) -> deque[float]:
        starts = self._starts.get(person, deque())
        while starts and starts[0] <= self._clock() - RATE_WINDOW_S:
            starts.popleft()
        return starts

    def _today(self) -> Counter[str]:
        day = datetime.fromtimestamp(self._clock(), timezone.utc).date()
        if day != self._day:
            self._day = day
            self._used.clear()
        return self._used


class RunQueue:
    """Running slots, granted first come first served; a workspace at its own limit is passed over."""

    def __init__(self, max_running: int, max_per_workspace: int) -> None:
        self._max_running = max_running
        self._max_per_workspace = max_per_workspace
        self._running: Counter[str] = Counter()
        self._waiting: list[tuple[str, asyncio.Future]] = []

    @property
    def running(self) -> int:
        return sum(self._running.values())

    @property
    def waiting(self) -> int:
        return len(self._waiting)

    async def acquire(self, workspace: str, wait_s: float) -> None:
        turn = asyncio.get_running_loop().create_future()
        entry = (workspace, turn)
        self._waiting.append(entry)
        self._grant()
        try:
            async with asyncio.timeout(wait_s):
                await turn
        except BaseException as error:
            if entry in self._waiting:
                self._waiting.remove(entry)
            elif not turn.cancelled():
                self.release(workspace)
            if not isinstance(error, TimeoutError):
                raise
            if self._running[workspace] >= self._max_per_workspace:
                raise WorkspaceRunsReached(
                    f"Limit reached: a workspace can run code {self._max_per_workspace} times at the same moment. "
                    "Try again shortly."
                ) from None
            raise SandboxLimitReached(BUSY, "max_running") from None

    def release(self, workspace: str) -> None:
        self._running[workspace] -= 1
        if not self._running[workspace]:
            del self._running[workspace]
        self._grant()

    def _grant(self) -> None:
        for entry in list(self._waiting):
            if self.running >= self._max_running:
                return
            workspace, turn = entry
            if turn.done() or self._running[workspace] >= self._max_per_workspace:
                continue
            self._waiting.remove(entry)
            self._running[workspace] += 1
            turn.set_result(None)
