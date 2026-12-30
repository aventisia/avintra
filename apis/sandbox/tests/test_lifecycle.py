import asyncio
import json

import pytest

from app.docker_runtime_ee import ContainerState, SandboxInfo
from app.errors_ee import NoSuchSandbox, SandboxLimitReached, SandboxUnavailable, UserSandboxBusy
from app.lifecycle_ee import SandboxManager, clean_stderr
from tests.conftest import KEY_A, KEY_B, FakeRuntime, exec_output, make_settings

CONTEXT = {"tenant_id": "t1", "user_id": "u1", "conversation_id": "c1"}
OTHER_USER = {"tenant_id": "t1", "user_id": "u2", "conversation_id": "c1"}
SECOND_CHAT = {**CONTEXT, "conversation_id": "c2"}


def lease(manager, key=KEY_A):
    return manager.sessions[key].workspace_id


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


async def test_one_person_with_two_chats_has_one_sandbox(manager, runtime):
    first, created_first = await manager.create(KEY_A, CONTEXT)
    second, created_second = await manager.create(KEY_A, SECOND_CHAT)
    assert second is first and created_first and created_second
    assert len(runtime.containers) == 1 and runtime.removed == []


async def test_switching_chats_clears_the_working_files_and_starts_a_new_workspace(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    old_workspace = session.workspace_id
    await manager.write_file(KEY_A, old_workspace, "outputs/a.csv", b"chat one")
    await manager.exec(KEY_A, old_workspace, "print(1)", 5)
    switched, created = await manager.create(KEY_A, SECOND_CHAT)
    assert created and switched.run_number == 0 and switched.context == SECOND_CHAT
    assert switched.workspace_id != old_workspace
    assert runtime.cleared == [session.container_id]
    assert (session.container_id, "outputs/a.csv") not in runtime.files


async def test_creating_again_for_the_same_chat_keeps_its_files(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    workspace = session.workspace_id
    again, created = await manager.create(KEY_A, CONTEXT)
    assert not created and again.workspace_id == workspace and runtime.cleared == []


async def test_a_chat_that_lost_the_sandbox_to_another_chat_cannot_run_in_it(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    old_workspace = session.workspace_id
    await manager.create(KEY_A, SECOND_CHAT)
    runtime.files[(session.container_id, "inputs/b.txt")] = b"chat two"
    with pytest.raises(NoSuchSandbox):
        await manager.exec(KEY_A, old_workspace, "print(open('/workspace/inputs/b.txt').read())", 5)
    with pytest.raises(NoSuchSandbox):
        await manager.write_file(KEY_A, old_workspace, "inputs/a.txt", b"x")
    with pytest.raises(NoSuchSandbox):
        await manager.read_file(KEY_A, old_workspace, "inputs/b.txt", 100)


async def test_a_run_is_audited_under_the_chat_it_ran_in(manager):
    await manager.create(KEY_A, CONTEXT)
    first = await manager.exec(KEY_A, lease(manager), "print(1)", 5)
    await manager.create(KEY_A, SECOND_CHAT)
    second = await manager.exec(KEY_A, lease(manager), "print(2)", 5)
    entries = [first.audit_entry, second.audit_entry]
    assert [(entry["conversation_id"], entry["code"], entry["outcome"]) for entry in entries] == [
        ("c1", "print(1)", "success"),
        ("c2", "print(2)", "success"),
    ]


async def test_switching_chats_while_code_runs_is_refused_and_leaves_the_files_alone(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    async with session.lock:
        with pytest.raises(UserSandboxBusy):
            await manager.create(KEY_A, SECOND_CHAT)
    assert manager.sessions[KEY_A] is session and session.context == CONTEXT and runtime.cleared == []


async def test_the_same_chat_may_create_while_its_code_runs(manager):
    session, _ = await manager.create(KEY_A, CONTEXT)
    async with session.lock:
        again, created = await manager.create(KEY_A, CONTEXT)
    assert again is session and not created


async def test_a_sandbox_that_cannot_be_cleared_for_another_chat_is_replaced(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.fail_clear = True
    switched, created = await manager.create(KEY_A, SECOND_CHAT)
    assert created and switched is not session and switched.container_id != session.container_id
    assert runtime.removed == [session.container_id] and list(manager.sessions) == [KEY_A]
    assert switched.context == SECOND_CHAT and switched.previous_end is None


async def test_a_sandbox_that_hangs_while_being_cleared_is_replaced_and_does_not_block_other_people(manager, runtime, monkeypatch):
    monkeypatch.setattr("app.lifecycle_ee.WIPE_TIMEOUT_S", 0.05)

    async def hang(*args):
        await asyncio.sleep(3600)

    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.clear_workspace = hang
    switched, created = await manager.create(KEY_A, SECOND_CHAT)
    assert created and switched.container_id != session.container_id
    assert runtime.removed == [session.container_id]
    assert not manager._create_lock.locked() and not session.lock.locked()
    other, _ = await manager.create(KEY_B, OTHER_USER)
    assert other.container_id != switched.container_id


async def test_the_server_wide_limit_is_not_a_per_user_one(runtime, audit, clock):
    manager = SandboxManager(make_settings(max_live=1), runtime, audit, clock=clock)
    await manager.create(KEY_A, CONTEXT)
    with pytest.raises(SandboxLimitReached) as refused:
        await manager.create(KEY_B, OTHER_USER)
    assert not isinstance(refused.value, UserSandboxBusy)
    await manager.create(KEY_A, SECOND_CHAT)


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
        await manager.exec(KEY_A, "w" * 32, "print(1)", 10)


async def test_exec_returns_output_and_files(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.new_outputs = [("chart.png", 1234)]
    report = await manager.exec(KEY_A, lease(manager), "print('hi')", 10)
    assert report.stdout == "hi\n" and report.exit_code == 0
    assert report.files == [{"path": "chart.png", "size_bytes": 1234}]
    assert not report.timed_out and not report.oom_killed


async def test_kill_after_the_time_limit_is_a_timeout(settings, runtime, audit, clock):
    manager = SandboxManager(settings, runtime, audit, clock=clock, monotonic=iter([0.0, 11.0]).__next__)
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    report = await manager.exec(KEY_A, lease(manager), "while True: pass", 10)
    assert report.timed_out and not report.oom_killed
    assert runtime.killed, "leftover processes are cleaned up after a timeout"


async def test_early_kill_is_a_memory_failure(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    report = await manager.exec(KEY_A, lease(manager), "x = bytearray(4 * 10**9)", 60)
    assert report.oom_killed and not report.timed_out


async def test_dead_container_resets_the_workspace(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    runtime.states[session.container_id] = ContainerState(running=False, oom_killed=True)
    report = await manager.exec(KEY_A, lease(manager), "boom", 60)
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
    report = await manager.exec(KEY_A, lease(manager), "x = bytearray(4 * 10**9)", 60)
    assert report.workspace_reset and report.oom_killed
    assert report.exit_code is None, "gVisor's 128 never reaches the model"
    assert KEY_A not in manager.sessions


async def test_a_crashed_run_in_a_live_sandbox_keeps_the_workspace_and_kills_nothing(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=139)
    report = await manager.exec(KEY_A, lease(manager), "import ctypes; ctypes.string_at(0)", 60)
    assert not report.workspace_reset and KEY_A in manager.sessions
    assert not runtime.killed


async def test_unresponsive_sandbox_is_destroyed_and_reported(manager, runtime, monkeypatch):
    await manager.create(KEY_A, CONTEXT)
    runtime.hang = True
    monkeypatch.setattr("app.lifecycle_ee.WALL_GRACE_S", 0)
    report = await manager.exec(KEY_A, lease(manager), "print(1)", 1)
    assert report.workspace_reset and report.timed_out
    assert KEY_A not in manager.sessions and runtime.removed


async def test_runtime_error_with_dead_container_drops_the_session(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)

    async def boom(*args, **_):
        raise SandboxUnavailable("gone")

    runtime.run_python = boom
    runtime.containers.pop(session.container_id)
    with pytest.raises(SandboxUnavailable):
        await manager.exec(KEY_A, lease(manager), "print(1)", 5)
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
        await manager.exec(KEY_A, lease(manager), "print(1)", 5)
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


async def test_a_second_run_while_code_runs_is_refused_and_runs_never_overlap(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    running = 0
    peak = 0

    async def slow(*args, **_):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.05)
        running -= 1
        return exec_output()

    runtime.run_python = slow
    results = await asyncio.gather(
        *(manager.exec(KEY_A, lease(manager), "pass", 5) for _ in range(3)), return_exceptions=True
    )
    assert sum(isinstance(item, UserSandboxBusy) for item in results) == 2
    assert peak == 1


async def test_audit_line_holds_conversation_code_and_result_without_output(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.new_outputs = [("out.csv", 10)]
    report = await manager.exec(KEY_A, lease(manager), "print('x')  # token=abcdef123456", 10)  # gitleaks:allow
    entry = report.audit_entry
    assert entry["conversation_id"] == "c1"
    assert entry["files"] == ["out.csv"] and entry["exit_code"] == 0 and entry["error"] is None
    assert entry["outcome"] == "success"
    assert "abcdef123456" not in entry["code"]
    assert not {"stdout", "stderr", "ts", "tenant_id", "user_id", "code_sha256"} & entry.keys()


def test_audit_redacts_code_before_truncating(audit):
    code = "a" * 19_992 + " token=abcdef123456"  # gitleaks:allow
    entry = audit.build_entry(
        context={"tenant_id": "t1", "user_id": "u1", "conversation_id": "c1"},
        sandbox_id="abc123",
        code=code,
        result={"error": None, "exit_code": 0},
    )
    assert "abcdef123456" not in entry["code"] and entry["code_truncated"]
    assert len(entry["code"]) == 20_000


async def test_a_run_that_failed_in_docker_carries_its_audit_entry(manager, runtime):
    await manager.create(KEY_A, CONTEXT)

    async def broken(*args, **_):
        raise SandboxUnavailable("docker down")

    runtime.run_python = broken
    with pytest.raises(SandboxUnavailable) as refused:
        await manager.exec(KEY_A, lease(manager), "print(1)", 10)
    entry = refused.value.audit_entry
    assert entry["error"] == "unavailable" and entry["outcome"] == "error" and entry["conversation_id"] == "c1"


async def test_a_run_that_crashed_unexpectedly_still_carries_its_audit_entry(manager, runtime):
    await manager.create(KEY_A, CONTEXT)

    async def crashed(*args, **_):
        raise RuntimeError("socket closed")

    runtime.run_python = crashed
    with pytest.raises(SandboxUnavailable) as refused:
        await manager.exec(KEY_A, lease(manager), "print(1)", 10)
    entry = refused.value.audit_entry
    assert entry["error"] == "unavailable" and entry["outcome"] == "error" and entry["code"] == "print(1)"


async def test_a_file_operation_that_hangs_resets_the_sandbox(manager, runtime, monkeypatch):
    monkeypatch.setattr("app.lifecycle_ee.FILE_TIMEOUT_S", 0.05)

    async def hang(*args):
        await asyncio.sleep(3600)

    runtime.write_file = hang
    await manager.create(KEY_A, CONTEXT)
    with pytest.raises(SandboxUnavailable):
        await manager.write_file(KEY_A, lease(manager), "inputs/a.txt", b"x")
    assert manager.sessions == {}


async def test_a_sandbox_that_cannot_clean_up_after_a_kill_is_reset(manager, runtime):
    async def cannot_fork(*args):
        raise SandboxUnavailable("cannot fork")

    runtime.kill_code_processes = cannot_fork
    runtime.next_output = exec_output(exit_code=137)
    await manager.create(KEY_A, CONTEXT)
    report = await manager.exec(KEY_A, lease(manager), "while 1: pass", 1)
    assert report.workspace_reset and manager.sessions == {}


async def test_a_chat_that_comes_back_is_told_its_files_were_cleared_when_another_chat_took_over(manager):
    first, _ = await manager.create(KEY_A, CONTEXT)
    assert first.previous_end is None
    await manager.create(KEY_A, SECOND_CHAT)
    again, created = await manager.create(KEY_A, CONTEXT)
    assert created and again.previous_end == "switched"
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end == "switched", "the session keeps what it was told at creation"


async def test_a_chat_never_left_is_told_nothing_when_another_chat_starts(manager):
    await manager.create(KEY_A, CONTEXT)
    second, _ = await manager.create(KEY_A, SECOND_CHAT)
    assert second.previous_end is None


async def test_a_workspace_keeps_reporting_why_its_predecessor_went_away_until_it_runs_code(manager):
    await manager.create(KEY_A, CONTEXT)
    await manager.create(KEY_A, SECOND_CHAT)
    session, _ = await manager.create(KEY_A, CONTEXT)
    assert session.run_number == 0 and session.previous_end == "switched"
    await manager.exec(KEY_A, lease(manager), "print(1)", 60)
    assert session.run_number == 1


async def test_a_chat_is_still_told_about_a_reap_after_another_chat_used_the_sandbox(manager, clock):
    await manager.create(KEY_A, CONTEXT)
    clock.now += 10_000
    await manager.reap_once()
    await manager.create(KEY_A, SECOND_CHAT)
    await manager.exec(KEY_A, lease(manager), "print(1)", 5)
    back, _ = await manager.create(KEY_A, CONTEXT)
    assert back.previous_end == "reaped"
    await manager.destroy(KEY_A)
    reborn, _ = await manager.create(KEY_A, CONTEXT)
    assert reborn.previous_end is None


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
    assert (await manager.exec(KEY_A, lease(manager), "boom", 60)).workspace_reset
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end is None


async def test_only_the_latest_departures_are_remembered(manager, monkeypatch):
    monkeypatch.setattr("app.lifecycle_ee.DEPARTED_MEMORY", 2)
    for index in range(3):
        key = f"{index:064x}"
        await manager.create(key, CONTEXT)
        await manager._drop(manager.sessions[key], "reaped")
    assert list(manager._departed) == [(f"{1:064x}", "c1"), (f"{2:064x}", "c1")]


async def test_a_sandbox_the_runtime_killed_hides_its_exit_code_and_internal_stderr(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)

    async def stopped_answering(*args):
        raise SandboxUnavailable("the sandbox stopped answering")

    gvisor = b'waiting on pid 8: waiting on PID 8 in sandbox "abc": urpc method "containerManager.WaitPID" failed: EOF\n'
    runtime.next_output = exec_output(exit_code=128, stderr=gvisor)
    runtime.states[session.container_id] = ContainerState(running=True, oom_killed=False)
    runtime.list_new_outputs = stopped_answering
    report = await manager.exec(KEY_A, lease(manager), "x = bytearray(4 * 10**9)", 60)
    assert report.workspace_reset and report.exit_code is None and report.stderr == ""


async def test_a_timeout_keeps_its_exit_code(settings, runtime, audit, clock):
    manager = SandboxManager(settings, runtime, audit, clock=clock, monotonic=iter([0.0, 11.0]).__next__)
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    report = await manager.exec(KEY_A, lease(manager), "while True: pass", 10)
    assert report.timed_out and report.exit_code == 137


async def test_a_run_stopped_at_the_output_limit_is_neither_a_timeout_nor_a_memory_failure(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137, stdout=b"x" * 10, stdout_truncated=True, output_limit_hit=True)
    runtime.new_outputs = [("partial.csv", 7)]
    report = await manager.exec(KEY_A, lease(manager), "while True: print('x' * 100)", 60)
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
        report = await manager.exec(KEY_A, lease(manager), "raise SystemExit", 60)
        assert report.workspace_reset and report.exit_code == code


async def test_a_memory_kill_in_a_dead_container_keeps_exit_code_137(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    runtime.states[session.container_id] = ContainerState(running=False, oom_killed=True)
    report = await manager.exec(KEY_A, lease(manager), "x = bytearray(4 * 10**9)", 60)
    assert report.workspace_reset and report.oom_killed and report.exit_code == 137


async def test_a_timeout_in_a_dead_container_keeps_exit_code_137(settings, runtime, audit, clock):
    manager = SandboxManager(settings, runtime, audit, clock=clock, monotonic=iter([0.0, 11.0]).__next__)
    session, _ = await manager.create(KEY_A, CONTEXT)
    runtime.next_output = exec_output(exit_code=137)
    runtime.states[session.container_id] = ContainerState(running=False, oom_killed=False)
    report = await manager.exec(KEY_A, lease(manager), "while True: pass", 10)
    assert report.timed_out and report.workspace_reset and report.exit_code == 137


async def test_a_wedged_sandbox_is_not_remembered_because_the_run_reported_it(manager, runtime):
    await manager.create(KEY_A, CONTEXT)
    runtime.list_new_outputs = _fail_listing
    assert (await manager.exec(KEY_A, lease(manager), "print(1)", 60)).workspace_reset
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end is None


async def test_an_unresponsive_sandbox_is_not_remembered_because_the_run_reported_it(manager, runtime, monkeypatch):
    await manager.create(KEY_A, CONTEXT)
    runtime.hang = True
    monkeypatch.setattr("app.lifecycle_ee.WALL_GRACE_S", 0)
    assert (await manager.exec(KEY_A, lease(manager), "print(1)", 1)).workspace_reset
    runtime.hang = False
    assert (await manager.create(KEY_A, CONTEXT))[0].previous_end is None


async def test_a_sandbox_lost_under_a_call_is_remembered_as_lost(manager, runtime):
    session, _ = await manager.create(KEY_A, CONTEXT)

    async def gone(*args, **_):
        raise SandboxUnavailable("gone")

    runtime.run_python = gone
    runtime.containers.pop(session.container_id)
    with pytest.raises(SandboxUnavailable):
        await manager.exec(KEY_A, lease(manager), "print(1)", 5)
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


async def test_destroy_leaves_a_sandbox_another_chat_took_over(manager):
    session, _ = await manager.create(KEY_A, CONTEXT)
    ended_call = session.workspace_id
    await manager.create(KEY_A, SECOND_CHAT)
    assert not await manager.destroy(KEY_A, ended_call)
    assert await manager.destroy(KEY_A, session.workspace_id)
