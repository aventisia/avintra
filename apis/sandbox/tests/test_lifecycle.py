import asyncio
import json

import pytest

from app.docker_runtime_ee import ContainerState, SandboxInfo
from app.errors_ee import NoSuchSandbox, SandboxLimitReached, SandboxUnavailable, UserSandboxBusy
from app.lifecycle_ee import SandboxManager, clean_stderr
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
        with pytest.raises(UserSandboxBusy):
            await manager.create(KEY_B, {**CONTEXT, "conversation_id": "c2"})
    assert list(manager.sessions) == [KEY_A]


async def test_the_server_wide_limit_is_not_the_per_user_one(runtime, audit, clock):
    manager = SandboxManager(make_settings(max_live=1), runtime, audit, clock=clock)
    await manager.create(KEY_A, CONTEXT)
    with pytest.raises(SandboxLimitReached) as refused:
        await manager.create(KEY_B, OTHER_USER)
    assert not isinstance(refused.value, UserSandboxBusy)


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
    assert report.exit_code is None, "gVisor's 128 never reaches the model"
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


async def test_a_fresh_sandbox_reports_why_the_previous_one_for_the_chat_went_away(manager):
    first, _ = await manager.create(KEY_A, CONTEXT)
    assert first.previous_end is None
    await manager.create(KEY_B, {**CONTEXT, "conversation_id": "c2"})
    again, created = await manager.create(KEY_A, CONTEXT)
    assert created and again.previous_end == "replaced"
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end == "replaced", "the session keeps what it was told at creation"


async def test_a_sandbox_keeps_reporting_why_its_predecessor_went_away_until_it_runs_code(manager):
    await manager.create(KEY_A, CONTEXT)
    await manager.create(KEY_B, {**CONTEXT, "conversation_id": "c2"})
    session, _ = await manager.create(KEY_A, CONTEXT)
    assert session.run_number == 0 and session.previous_end == "replaced"
    await manager.exec(KEY_A, "print(1)", 60)
    assert session.run_number == 1


async def test_an_idle_reap_is_remembered_once(manager, clock):
    await manager.create(KEY_A, CONTEXT)
    clock.now += 10_000
    await manager.reap_once()
    reborn, _ = await manager.create(KEY_A, CONTEXT)
    assert reborn.previous_end == "reaped"
    await manager.destroy(KEY_A)
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end is None


async def test_a_reset_the_run_already_reported_is_not_remembered_again(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    runtime.states[session.container_id] = ContainerState(running=False, oom_killed=True)
    assert (await manager.exec(KEY_A, "boom", 60)).workspace_reset
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end is None


async def test_only_the_latest_departures_are_remembered(manager, monkeypatch):
    monkeypatch.setattr("app.lifecycle_ee.DEPARTED_MEMORY", 2)
    for index in range(3):
        key = f"{index:064x}"
        await manager.create(key, CONTEXT)
        await manager._drop(manager.sessions[key], "reaped")
    assert list(manager._departed) == [f"{1:064x}", f"{2:064x}"]


async def test_a_sandbox_the_runtime_killed_hides_its_exit_code_and_internal_stderr(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)

    async def stopped_answering(*args):
        raise SandboxUnavailable("the sandbox stopped answering")

    gvisor = b'waiting on pid 8: waiting on PID 8 in sandbox "abc": urpc method "containerManager.WaitPID" failed: EOF\n'
    runtime.next_output = exec_output(exit_code=128, stderr=gvisor)
    runtime.states[session.container_id] = ContainerState(running=True, oom_killed=False)
    runtime.list_new_outputs = stopped_answering
    report = await manager.exec(KEY_A, "x = bytearray(4 * 10**9)", 60)
    assert report.workspace_reset and report.exit_code is None and report.stderr == ""


async def test_a_timeout_keeps_its_exit_code(settings, runtime, audit, clock):
    manager = SandboxManager(settings, runtime, audit, clock=clock, monotonic=iter([0.0, 11.0]).__next__)
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    report = await manager.exec(KEY_A, "while True: pass", 10)
    assert report.timed_out and report.exit_code == 137


async def test_a_run_stopped_at_the_output_limit_is_neither_a_timeout_nor_a_memory_failure(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137, stdout=b"x" * 10, stdout_truncated=True, output_limit_hit=True)
    runtime.new_outputs = [("partial.csv", 7)]
    report = await manager.exec(KEY_A, "while True: print('x' * 100)", 60)
    assert report.output_limit_hit and report.exit_code is None
    assert not report.timed_out and not report.oom_killed and not report.workspace_reset
    assert report.files == [{"path": "partial.csv", "size_bytes": 7}] and KEY_A in manager.sessions
    assert not runtime.killed, "the runtime already stopped the code processes"


def test_clean_stderr_drops_the_bootstrap_frames_and_keeps_the_users_own():
    raw = (
        "Traceback (most recent call last):\n"
        '  File "<string>", line 1, in <module>\n'
        '  File "<frozen runpy>", line 287, in run_path\n'
        '  File "<frozen runpy>", line 98, in _run_module_code\n'
        '  File "<frozen runpy>", line 88, in _run_code\n'
        '  File "/workspace/.run/1.py", line 2, in <module>\n'
        "    1 / 0\n"
        "ZeroDivisionError: division by zero\n"
    )
    assert clean_stderr(raw) == (
        "Traceback (most recent call last):\n"
        '  File "/workspace/.run/1.py", line 2, in <module>\n'
        "    1 / 0\n"
        "ZeroDivisionError: division by zero\n"
    )


async def _fail_listing(*args):
    raise SandboxUnavailable("the sandbox stopped answering")


async def test_a_run_that_finished_keeps_its_exit_code_when_the_listing_afterwards_fails(manager, runtime):
    for code in (0, 1, 2):
        await manager.create(KEY_A, CONTEXT)
        runtime.list_new_outputs = _fail_listing
        runtime.next_output = exec_output(exit_code=code)
        report = await manager.exec(KEY_A, "raise SystemExit", 60)
        assert report.workspace_reset and report.exit_code == code


async def test_a_memory_kill_in_a_dead_container_keeps_exit_code_137(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    runtime.states[session.container_id] = ContainerState(running=False, oom_killed=True)
    report = await manager.exec(KEY_A, "x = bytearray(4 * 10**9)", 60)
    assert report.workspace_reset and report.oom_killed and report.exit_code == 137


async def test_a_timeout_in_a_dead_container_keeps_exit_code_137(settings, runtime, audit, clock):
    manager = SandboxManager(settings, runtime, audit, clock=clock, monotonic=iter([0.0, 11.0]).__next__)
    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    runtime.states[session.container_id] = ContainerState(running=False, oom_killed=False)
    report = await manager.exec(KEY_A, "while True: pass", 10)
    assert report.timed_out and report.workspace_reset and report.exit_code == 137


async def test_a_wedged_sandbox_is_not_remembered_because_the_run_reported_it(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.list_new_outputs = _fail_listing
    assert (await manager.exec(KEY_A, "print(1)", 60)).workspace_reset
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end is None


async def test_an_unresponsive_sandbox_is_not_remembered_because_the_run_reported_it(manager, runtime, monkeypatch):
    await manager.create(KEY_A, CONTEXT)
    runtime.hang = True
    monkeypatch.setattr("app.lifecycle_ee.WALL_GRACE_S", 0)
    assert (await manager.exec(KEY_A, "print(1)", 1)).workspace_reset
    runtime.hang = False
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end is None


async def test_a_sandbox_lost_under_a_call_is_remembered_as_lost(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)

    async def gone(*args):
        raise SandboxUnavailable("gone")

    runtime.run_python = gone
    runtime.containers.pop(session.container_id)
    with pytest.raises(SandboxUnavailable):
        await manager.exec(KEY_A, "print(1)", 5)
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end == "lost"


def test_clean_stderr_keeps_a_string_frame_that_belongs_to_the_users_code():
    raw = (
        "Traceback (most recent call last):\n"
        '  File "<string>", line 1, in <module>\n'
        '  File "<frozen runpy>", line 88, in _run_code\n'
        '  File "/workspace/.run/1.py", line 1, in <module>\n'
        '  File "<string>", line 1, in <module>\n'
        "ZeroDivisionError: division by zero\n"
    )
    assert clean_stderr(raw) == (
        "Traceback (most recent call last):\n"
        '  File "/workspace/.run/1.py", line 1, in <module>\n'
        '  File "<string>", line 1, in <module>\n'
        "ZeroDivisionError: division by zero\n"
    )
