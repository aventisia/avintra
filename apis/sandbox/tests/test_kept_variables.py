from app.audit_ee import AuditLog
from app.lifecycle_ee import SandboxManager
from tests.conftest import KEY_A, FakeRuntime, exec_output, make_settings

CONTEXT = {"tenant_id": "t1", "user_id": "u1", "conversation_id": "c1"}
SECOND_CHAT = {**CONTEXT, "conversation_id": "c2"}


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def build():
    runtime, clock = FakeRuntime(), Clock()
    return SandboxManager(make_settings(), runtime, AuditLog(20_000), clock=clock), runtime, clock


async def run(manager, keep, context=CONTEXT, fresh=False):
    session, _ = await manager.create(KEY_A, context, fresh=fresh)
    return await manager.exec(KEY_A, session.workspace_id, "x = 1", 60, keep)


async def test_variables_stay_between_runs_and_nothing_is_reported_lost():
    manager, runtime, _ = build()
    assert not (await run(manager, True)).variables_lost
    assert not (await run(manager, True)).variables_lost
    assert len(runtime.kernels) == 1


async def test_a_run_without_the_switch_keeps_no_variables():
    manager, runtime, _ = build()
    assert not (await run(manager, False)).variables_lost
    assert not runtime.kernels


async def test_a_sandbox_with_variables_is_kept_idle_for_longer():
    manager, _, clock = build()
    await run(manager, True)
    clock.now += 500
    await manager.reap_once()
    assert KEY_A in manager.sessions
    clock.now += 101
    await manager.reap_once()
    assert KEY_A not in manager.sessions


async def test_the_next_run_is_told_once_that_variables_went_with_the_sandbox():
    manager, _, clock = build()
    await run(manager, True)
    clock.now += 10_000
    await manager.reap_once()
    assert (await run(manager, True)).variables_lost
    assert not (await run(manager, True)).variables_lost


async def test_a_run_that_is_stopped_says_the_variables_are_gone():
    manager, runtime, _ = build()
    await run(manager, True)
    runtime.next_output = exec_output(exit_code=137)
    assert (await run(manager, True)).variables_lost
    runtime.next_output = exec_output()
    assert not (await run(manager, True)).variables_lost


async def test_variables_cleared_for_another_chat_or_a_saved_automation_are_reported():
    manager, _, _ = build()
    await run(manager, True)
    assert not (await run(manager, True, SECOND_CHAT)).variables_lost
    assert (await run(manager, True)).variables_lost
    await run(manager, None, fresh=True)
    assert (await run(manager, True)).variables_lost


async def test_a_run_in_its_own_process_leaves_the_variables():
    manager, runtime, _ = build()
    await run(manager, True)
    await run(manager, None)
    assert len(runtime.kernels) == 1
    assert not (await run(manager, True)).variables_lost


async def test_switching_off_discards_the_variables():
    manager, runtime, _ = build()
    await run(manager, True)
    await run(manager, False)
    assert not runtime.kernels
