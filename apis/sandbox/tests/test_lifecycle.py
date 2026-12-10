import asyncio
import json

import pytest

from app.docker_runtime_ee import ContainerState, SandboxInfo
from app.errors_ee import NoSuchSandbox, SandboxLimitReached, SandboxUnavailable
from app.lifecycle_ee import SandboxManager
from tests.conftest import KEY_A, KEY_B, FakeRuntime, exec_output, make_settings

CONTEXT = {"tenant_id": "t1", "user_id": "u1", "conversation_id": "c1"}
OTHER_USER = {"tenant_id": "t1", "user_id": "u2", "conversation_id": "c1"}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def manager(settings, runtime, audit, clock):
    return SandboxManager(settings, runtime, audit, clock=clock)


async def test_create_is_idempotent_per_session(manager, runtime):
    first, created_first = await manager.create(KEY_A, CONTEXT)
    second, created_second = await manager.create(KEY_A, CONTEXT)
    assert first is second and created_first and not created_second
    assert len(runtime.containers) == 1


async def test_different_sessions_get_different_sandboxes(manager):
    first, _ = await manager.create(KEY_A, CONTEXT)
    second, _ = await manager.create(KEY_B, OTHER_USER)
    assert first.container_id != second.container_id


async def test_live_limit_fails_fast(runtime, audit, clock):
    manager = SandboxManager(make_settings(max_live=1), runtime, audit, clock=clock)
    await manager.create(KEY_A, CONTEXT)
    with pytest.raises(SandboxLimitReached):
        await manager.create(KEY_B, OTHER_USER)
    await manager.create(KEY_A, CONTEXT)


async def test_one_user_cannot_hold_more_than_their_share_and_replaces_their_idle_sandbox(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    await manager.create(KEY_B, {**CONTEXT, "conversation_id": "c2"})
    assert list(manager.sessions) == [KEY_B] and len(runtime.removed) == 1


async def test_a_user_whose_sandbox_is_running_code_is_refused_a_second_one(manager):
    first, _ = await manager.create(KEY_A, CONTEXT)
    async with first.lock:
        with pytest.raises(SandboxLimitReached):
            await manager.create(KEY_B, {**CONTEXT, "conversation_id": "c2"})
    assert list(manager.sessions) == [KEY_A]


async def test_another_users_sandbox_is_never_replaced(manager):
    await manager.create(KEY_A, CONTEXT)
    await manager.create(KEY_B, OTHER_USER)
    assert set(manager.sessions) == {KEY_A, KEY_B}


async def test_docker_failure_is_unavailable_and_leaves_no_session(manager, runtime):
    runtime.fail_create = True
    with pytest.raises(SandboxUnavailable):
        await manager.create(KEY_A, CONTEXT)
    assert manager.sessions == {}


async def test_exec_requires_a_sandbox(manager):
    with pytest.raises(NoSuchSandbox):
        await manager.exec(KEY_A, "print(1)", 10)


async def test_exec_returns_output_and_files(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.new_outputs = [("chart.png", 1234)]
    report = await manager.exec(KEY_A, "print('hi')", 10)
    assert report.stdout == "hi\n" and report.exit_code == 0
    assert report.files == [{"path": "chart.png", "size_bytes": 1234}]
    assert not report.timed_out and not report.oom_killed


async def test_kill_after_the_time_limit_is_a_timeout(settings, runtime, audit, clock):
    manager = SandboxManager(settings, runtime, audit, clock=clock, monotonic=iter([0.0, 11.0]).__next__)
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    report = await manager.exec(KEY_A, "while True: pass", 10)
    assert report.timed_out and not report.oom_killed
    assert runtime.killed, "leftover processes are cleaned up after a timeout"


async def test_early_kill_is_a_memory_failure(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    report = await manager.exec(KEY_A, "x = bytearray(4 * 10**9)", 60)
    assert report.oom_killed and not report.timed_out


async def test_dead_container_resets_the_workspace(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    runtime.states[session.container_id] = ContainerState(running=False, oom_killed=True)
    report = await manager.exec(KEY_A, "boom", 60)
    assert report.workspace_reset and report.oom_killed
    assert KEY_A not in manager.sessions
    new_session, created = await manager.create(KEY_A, CONTEXT)
    assert created


async def test_a_sandbox_that_died_under_the_run_is_reset_while_docker_still_lists_it_as_running(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)

    async def stopped_answering(*args):
        raise SandboxUnavailable("the sandbox stopped answering")

    runtime.next_output = exec_output(exit_code=128)
    runtime.states[session.container_id] = ContainerState(running=True, oom_killed=True)
    runtime.list_new_outputs = stopped_answering
    report = await manager.exec(KEY_A, "x = bytearray(4 * 10**9)", 60)
    assert report.workspace_reset and report.oom_killed
    assert KEY_A not in manager.sessions


async def test_a_crashed_run_in_a_live_sandbox_keeps_the_workspace_and_kills_nothing(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=139)
    report = await manager.exec(KEY_A, "import ctypes; ctypes.string_at(0)", 60)
    assert not report.workspace_reset and KEY_A in manager.sessions
    assert not runtime.killed


async def test_unresponsive_sandbox_is_destroyed_and_reported(manager, runtime, monkeypatch):
    await manager.create(KEY_A, CONTEXT)
    runtime.hang = True
    monkeypatch.setattr("app.lifecycle_ee.WALL_GRACE_S", 0)
    report = await manager.exec(KEY_A, "print(1)", 1)
    assert report.workspace_reset and report.timed_out
    assert KEY_A not in manager.sessions and runtime.removed


async def test_runtime_error_with_dead_container_drops_the_session(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)

    async def boom(*args):
        raise SandboxUnavailable("gone")

    runtime.run_python = boom
    runtime.containers.pop(session.container_id)
    with pytest.raises(SandboxUnavailable):
        await manager.exec(KEY_A, "print(1)", 5)
    assert KEY_A not in manager.sessions


async def test_idle_sandbox_is_reaped_but_busy_one_is_not(manager, clock, runtime):
    await manager.create(KEY_A, CONTEXT)
    clock.now += 601
    session_b, _ = await manager.create(KEY_B, CONTEXT)
    await session_b.lock.acquire()
    clock.now += 601
    await manager.reap_once()
    assert KEY_A not in manager.sessions and KEY_B in manager.sessions
    session_b.lock.release()
    await manager.reap_once()
    assert manager.sessions == {} and len(runtime.removed) == 2


async def test_sandbox_past_its_lifetime_is_reaped_even_when_active(manager, clock):
    await manager.create(KEY_A, CONTEXT)
    for _ in range(30):
        clock.now += 500
        await manager.exec(KEY_A, "print(1)", 5)
    await manager.reap_once()
    assert manager.sessions == {}


async def test_startup_sweep_removes_every_leftover_sandbox(manager, runtime, clock):
    runtime.containers = {
        "young" + "0" * 59: {"session_key": KEY_A, "created": clock.now - 10, "running": True},
        "stopped" + "0" * 57: {"session_key": KEY_B, "created": clock.now - 10, "running": False},
        "ancient" + "0" * 57: {"session_key": "c" * 64, "created": clock.now - 99999, "running": True},
        "nolabel" + "0" * 57: {"session_key": "", "created": clock.now, "running": True},
    }
    await manager.startup_sweep()
    assert manager.sessions == {}
    assert len(runtime.removed) == 4 and manager.swept


async def test_execs_of_one_session_never_overlap(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    running = 0
    peak = 0

    async def slow(*args):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        return exec_output()

    runtime.run_python = slow
    await asyncio.gather(*(manager.exec(KEY_A, "pass", 5) for _ in range(4)))
    assert peak == 1


async def test_audit_line_holds_person_conversation_code_and_result(manager, runtime, tmp_path):
    await manager.create(KEY_A, CONTEXT)
    runtime.new_outputs = [("out.csv", 10)]
    await manager.exec(KEY_A, "print('x')  # token=abcdef123456", 10)  # gitleaks:allow
    lines = [json.loads(line) for path in (tmp_path / "audit").glob("audit-*.jsonl") for line in path.read_text().splitlines()]
    assert len(lines) == 1
    entry = lines[0]
    assert (entry["tenant_id"], entry["user_id"], entry["conversation_id"]) == ("t1", "u1", "c1")
    assert entry["files"] == ["out.csv"] and entry["exit_code"] == 0 and entry["error"] is None
    assert entry["stdout"] == "hi\n"
    assert "abcdef123456" not in entry["code"] and len(entry["code_sha256"]) == 64


async def test_a_run_that_failed_in_docker_is_still_audited(manager, runtime, tmp_path):
    await manager.create(KEY_A, CONTEXT)

    async def broken(*args):
        raise SandboxUnavailable("docker down")

    runtime.run_python = broken
    with pytest.raises(SandboxUnavailable):
        await manager.exec(KEY_A, "print(1)", 10)
    lines = [json.loads(line) for path in (tmp_path / "audit").glob("audit-*.jsonl") for line in path.read_text().splitlines()]
    assert len(lines) == 1 and lines[0]["error"] == "unavailable" and lines[0]["user_id"] == "u1"


async def test_a_file_operation_that_hangs_resets_the_sandbox(manager, runtime, monkeypatch):
    monkeypatch.setattr("app.lifecycle_ee.FILE_TIMEOUT_S", 0.05)

    async def hang(*args):
        await asyncio.sleep(3600)

    runtime.write_file = hang
    await manager.create(KEY_A, CONTEXT)
    with pytest.raises(SandboxUnavailable):
        await manager.write_file(KEY_A, "inputs/a.txt", b"x")
    assert manager.sessions == {}


async def test_a_sandbox_that_cannot_clean_up_after_a_kill_is_reset(manager, runtime):
    async def cannot_fork(*args):
        raise SandboxUnavailable("cannot fork")

    runtime.kill_code_processes = cannot_fork
    runtime.next_output = exec_output(exit_code=137)
    await manager.create(KEY_A, CONTEXT)
    report = await manager.exec(KEY_A, "while 1: pass", 1)
    assert report.workspace_reset and manager.sessions == {}
