import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.capacity_ee import RunQueue, host_available_memory
from app.config import ConfigError, load_settings
from app.errors_ee import (
    DailyTimeReached,
    NoSuchSandbox,
    RunsPerMinuteReached,
    SandboxLimitReached,
    WorkspaceRunsReached,
)
from app.lifecycle_ee import EVICT_MIN_IDLE_S, SandboxManager
from app.main_ee import create_app
from tests.conftest import KEY_A, KEY_B, TOKEN, FakeRuntime, exec_output, make_settings

KEY_C = "c" * 64
AUTH = {"Authorization": f"Bearer {TOKEN}"}
GIGABYTE = 1024**3


def context(user: str, tenant: str = "t1", conversation: str = "c1") -> dict:
    return {"tenant_id": tenant, "user_id": user, "conversation_id": conversation}


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


def make_manager(runtime, audit, clock, available_memory=None, **settings) -> SandboxManager:
    return SandboxManager(
        make_settings(**settings), runtime, audit, clock=clock, available_memory=available_memory
    )


async def run(manager, key, code="pass"):
    return await manager.exec(key, manager.sessions[key].workspace_id, code, 5)


def gate_runs(runtime) -> asyncio.Event:
    gate = asyncio.Event()

    async def held(*args, **_):
        await gate.wait()
        return exec_output()

    runtime.run_python = held
    return gate


async def settle():
    for _ in range(20):
        await asyncio.sleep(0)


async def test_a_run_waits_for_a_running_slot_and_then_runs(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_running=1, queue_wait_s=5)
    await manager.create(KEY_A, context("a"))
    await manager.create(KEY_B, context("b"))
    gate = gate_runs(runtime)
    first = asyncio.create_task(run(manager, KEY_A))
    await settle()
    second = asyncio.create_task(run(manager, KEY_B))
    await settle()
    assert not second.done() and "avintra_sandbox_runs_waiting 1\n" in manager.metrics()
    gate.set()
    await asyncio.gather(first, second)
    assert manager.counters["execs"] == 2


async def test_a_run_that_waited_too_long_is_refused_as_busy_and_holds_no_slot(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_running=1)
    await manager.create(KEY_A, context("a"))
    await manager.create(KEY_B, context("b"))
    gate = gate_runs(runtime)
    first = asyncio.create_task(run(manager, KEY_A))
    await settle()
    with pytest.raises(SandboxLimitReached) as refused:
        await run(manager, KEY_B)
    assert refused.value.code == "limit_reached" and not hasattr(refused.value, "audit_entry")
    gate.set()
    await first
    await run(manager, KEY_B)
    assert 'avintra_sandbox_refused_total{limit="max_running"} 1\n' in manager.metrics()


async def test_the_queue_is_first_come_first_served():
    queue = RunQueue(max_running=1, max_per_workspace=5)
    await queue.acquire("t1", 0)
    order = []

    async def take(name):
        await queue.acquire("t1", 5)
        order.append(name)
        queue.release("t1")

    tasks = [asyncio.create_task(take(name)) for name in ("first", "second", "third")]
    await settle()
    queue.release("t1")
    await asyncio.gather(*tasks)
    assert order == ["first", "second", "third"]


async def test_a_workspace_at_its_limit_is_passed_over_and_then_told_which_limit():
    queue = RunQueue(max_running=3, max_per_workspace=1)
    await queue.acquire("t1", 0)
    held_back = asyncio.create_task(queue.acquire("t1", 0.05))
    await settle()
    await queue.acquire("t2", 0)
    with pytest.raises(WorkspaceRunsReached, match="1 times at the same moment"):
        await held_back
    assert queue.running == 2 and queue.waiting == 0


async def test_a_cancelled_wait_leaves_no_slot_behind():
    queue = RunQueue(max_running=1, max_per_workspace=5)
    await queue.acquire("t1", 0)
    waiting = asyncio.create_task(queue.acquire("t1", 5))
    await settle()
    queue.release("t1")
    waiting.cancel()
    await asyncio.gather(waiting, return_exceptions=True)
    assert queue.running == 0 and queue.waiting == 0


async def test_a_person_over_the_runs_per_minute_is_refused_at_once_and_others_are_not(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, runs_per_minute=2)
    await manager.create(KEY_A, context("a"))
    await manager.create(KEY_B, context("b"))
    await run(manager, KEY_A)
    await run(manager, KEY_A)
    with pytest.raises(RunsPerMinuteReached, match="2 times a minute"):
        await run(manager, KEY_A)
    await run(manager, KEY_B)
    clock.now += 61
    await run(manager, KEY_A)


async def test_a_workspace_out_of_daily_time_is_refused_until_midnight_utc(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, workspace_daily_seconds=14400, max_live=5)
    await manager.create(KEY_A, context("a"))
    await manager.create(KEY_B, context("b", tenant="t2"))

    async def long_run(*args, **_):
        clock.now += 14400
        return exec_output()

    runtime.run_python = long_run
    await run(manager, KEY_A)
    with pytest.raises(DailyTimeReached, match="4 hours"):
        await run(manager, KEY_A)
    await run(manager, KEY_B)
    clock.now += 86400
    await run(manager, KEY_A)


async def test_a_person_over_a_limit_gets_no_new_sandbox_and_removes_nobody(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, runs_per_minute=1, max_live=1)
    await manager.create(KEY_A, context("a"))
    await run(manager, KEY_A)
    await manager.destroy(KEY_A)
    await manager.create(KEY_B, context("b"))
    manager.sessions[KEY_B].last_used -= EVICT_MIN_IDLE_S
    with pytest.raises(RunsPerMinuteReached):
        await manager.create(KEY_A, context("a"))
    assert list(manager.sessions) == [KEY_B]


async def test_the_least_recently_used_idle_sandbox_makes_room_and_its_chat_is_told(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_live=2)
    await manager.create(KEY_A, context("a"))
    clock.now += 10
    await manager.create(KEY_B, context("b"))
    clock.now += EVICT_MIN_IDLE_S
    await manager.create(KEY_C, context("c"))
    assert set(manager.sessions) == {KEY_B, KEY_C} and manager.counters["evictions"] == 1
    clock.now += EVICT_MIN_IDLE_S
    again, created = await manager.create(KEY_A, context("a"))
    assert created and again.previous_end == "evicted"


async def test_a_sandbox_whose_files_are_still_being_read_is_not_removed(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_live=1)
    session, _ = await manager.create(KEY_A, context("a"))
    await manager.write_file(KEY_A, session.workspace_id, "outputs/a.csv", b"x")
    await run(manager, KEY_A)
    clock.now += EVICT_MIN_IDLE_S - 1
    with pytest.raises(SandboxLimitReached):
        await manager.create(KEY_B, context("b"))
    assert await manager.read_file(KEY_A, session.workspace_id, "outputs/a.csv", 100) == b"x"


async def test_a_sandbox_running_code_is_never_removed(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_live=1)
    await manager.create(KEY_A, context("a"))
    gate = gate_runs(runtime)
    running = asyncio.create_task(run(manager, KEY_A))
    await settle()
    clock.now += 10_000
    with pytest.raises(SandboxLimitReached):
        await manager.create(KEY_B, context("b"))
    gate.set()
    await running


async def test_low_memory_removes_an_idle_sandbox_before_admitting(runtime, audit, clock):
    available = [8 * GIGABYTE]
    manager = make_manager(runtime, audit, clock, available_memory=lambda: available[0], max_live=12)
    await manager.create(KEY_A, context("a"))
    clock.now += EVICT_MIN_IDLE_S
    available[0] = GIGABYTE + 1024**2
    original = runtime.remove

    async def remove_and_free(container_id):
        await original(container_id)
        available[0] = 3 * GIGABYTE

    runtime.remove = remove_and_free
    await manager.create(KEY_B, context("b"))
    assert list(manager.sessions) == [KEY_B] and manager.counters["evictions"] == 1


async def test_low_memory_removes_at_most_one_sandbox_that_would_not_free_enough(runtime, audit, clock):
    available = [8 * GIGABYTE]
    manager = make_manager(runtime, audit, clock, available_memory=lambda: available[0], max_live=12)
    await manager.create(KEY_A, context("a"))
    await manager.create(KEY_B, context("b"))
    clock.now += EVICT_MIN_IDLE_S
    available[0] = GIGABYTE
    with pytest.raises(SandboxLimitReached):
        await manager.create(KEY_C, context("c"))
    assert len(manager.sessions) == 1 and manager.counters["evictions"] == 1
    assert 'avintra_sandbox_refused_total{limit="memory"} 1\n' in manager.metrics()


async def test_the_idle_time_counts_from_the_end_of_a_file_read(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_live=1)
    session, _ = await manager.create(KEY_A, context("a"))
    await manager.write_file(KEY_A, session.workspace_id, "outputs/a.csv", b"x")
    original = runtime.read_file

    async def slow_read(*args):
        clock.now += EVICT_MIN_IDLE_S
        return await original(*args)

    runtime.read_file = slow_read
    await manager.read_file(KEY_A, session.workspace_id, "outputs/a.csv", 100)
    with pytest.raises(SandboxLimitReached):
        await manager.create(KEY_B, context("b"))


async def test_a_fresh_create_clears_the_sandbox_in_place_so_no_waiter_takes_it(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_live=1, queue_wait_s=5)
    session, _ = await manager.create(KEY_A, context("a"))
    workspace_id = session.workspace_id
    await manager.write_file(KEY_A, workspace_id, "outputs/a.csv", b"x")
    waiting = asyncio.create_task(manager.create(KEY_B, context("b")))
    await settle()
    again, created = await manager.create(KEY_A, context("a"), fresh=True)
    assert created and again is session and again.workspace_id != workspace_id and again.previous_end is None
    assert not waiting.done() and runtime.created == 1
    waiting.cancel()
    await asyncio.gather(waiting, return_exceptions=True)
    assert "avintra_sandbox_runs_waiting 0\n" in manager.metrics()


async def test_a_refused_fresh_create_leaves_the_sandbox_and_its_files(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, runs_per_minute=1)
    session, _ = await manager.create(KEY_A, context("a"))
    await manager.write_file(KEY_A, session.workspace_id, "outputs/a.csv", b"x")
    await run(manager, KEY_A)
    with pytest.raises(RunsPerMinuteReached):
        await manager.create(KEY_A, context("a"), fresh=True)
    assert await manager.read_file(KEY_A, session.workspace_id, "outputs/a.csv", 100) == b"x"


async def test_people_arriving_together_are_all_admitted_while_there_is_room(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_live=12, queue_wait_s=0.05)
    original = runtime.create

    async def slow_create(session_key):
        await asyncio.sleep(0.03)
        return await original(session_key)

    runtime.create = slow_create
    keys = [letter * 64 for letter in "abcdef"]
    await asyncio.gather(*(manager.create(key, context(key[:1])) for key in keys))
    assert len(manager.sessions) == 6


async def test_a_fresh_create_over_http_returns_a_cleared_workspace():
    app = create_app(make_settings(), FakeRuntime())
    body = {"context": context("a")}
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://sandbox") as client:
            first = (await client.put(f"/v1/sessions/{KEY_A}", json=body, headers=AUTH)).json()
            again = (await client.put(f"/v1/sessions/{KEY_A}", json=body, headers=AUTH)).json()
            fresh = (await client.put(f"/v1/sessions/{KEY_A}", json=body | {"fresh": True}, headers=AUTH)).json()
    assert again["workspace_id"] == first["workspace_id"] and not again["created"]
    assert fresh["workspace_id"] != first["workspace_id"] and fresh["created"]


async def test_low_memory_with_nothing_to_remove_is_busy(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, available_memory=lambda: GIGABYTE, memory_reserve_mb=1)
    with pytest.raises(SandboxLimitReached):
        await manager.create(KEY_A, context("a"))
    assert runtime.created == 0


async def test_a_waiting_person_gets_the_sandbox_that_frees_without_blocking_others(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_live=1, queue_wait_s=5)
    await manager.create(KEY_A, context("a"))
    waiting = asyncio.create_task(manager.create(KEY_B, context("b")))
    await settle()
    assert not waiting.done()
    assert (await manager.create(KEY_A, context("a")))[1] is False
    await manager.destroy(KEY_A)
    session, created = await waiting
    assert created and session.session_key == KEY_B
    assert "avintra_sandbox_first_run_wait_seconds_count 2\n" in manager.metrics()


async def test_a_run_whose_sandbox_was_removed_is_told_it_is_gone(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, max_live=1)
    session, _ = await manager.create(KEY_A, context("a"))
    workspace_id = session.workspace_id
    clock.now += EVICT_MIN_IDLE_S
    await manager.create(KEY_B, context("b"))
    with pytest.raises(NoSuchSandbox):
        await manager.exec(KEY_A, workspace_id, "pass", 5)


def test_available_memory_is_read_from_meminfo(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal: 100 kB\nMemAvailable:    2048 kB\n")
    assert host_available_memory(str(meminfo)) == 2048 * 1024
    assert host_available_memory(str(tmp_path / "missing")) is None


def test_defaults_are_the_target_load():
    settings = load_settings({"SANDBOX_API_TOKEN": "x" * 30})
    assert (settings.max_live, settings.max_running, settings.queue_wait_s) == (12, 4, 15)
    assert (settings.runs_per_minute, settings.workspace_max_running, settings.workspace_daily_seconds) == (10, 3, 14400)


@pytest.mark.parametrize(
    "name,value",
    [("SANDBOX_MAX_RUNNING", "0"), ("SANDBOX_RUNS_PER_MINUTE", "0"), ("SANDBOX_QUEUE_WAIT_S", "31")],
)
def test_settings_out_of_range_are_refused(name, value):
    with pytest.raises(ConfigError, match=name):
        load_settings({"SANDBOX_API_TOKEN": "x" * 30, name: value})


async def test_metrics_need_the_token_and_name_nobody():
    app = create_app(make_settings(runs_per_minute=1), FakeRuntime())
    body = {"context": context("person-name", tenant="workspace-name")}
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://sandbox") as client:
            assert (await client.get("/metrics")).status_code == 401
            workspace_id = (await client.put(f"/v1/sessions/{KEY_A}", json=body, headers=AUTH)).json()["workspace_id"]
            code = {"code": "pass", "workspace_id": workspace_id}
            await client.post(f"/v1/sessions/{KEY_A}/exec", json=code, headers=AUTH)
            refused = await client.post(f"/v1/sessions/{KEY_A}/exec", json=code, headers=AUTH)
            page = (await client.get("/metrics", headers=AUTH)).text
    assert refused.status_code == 429 and refused.json()["code"] == "runs_per_minute"
    assert "1 times a minute" in refused.json()["message"] and "audit_entry" not in refused.json()
    assert "avintra_sandbox_live 1\n" in page and "avintra_sandbox_idle 1\n" in page
    assert 'avintra_sandbox_refused_total{limit="runs_per_minute"} 1\n' in page
    assert 'avintra_sandbox_queue_wait_seconds_bucket{le="+Inf"} 1\n' in page
    for name in ("timeouts_total", "oom_kills_total", "evictions_total"):
        assert f"avintra_sandbox_{name} 0\n" in page
    assert "person-name" not in page and "workspace-name" not in page and KEY_A[:12] not in page
