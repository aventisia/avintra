import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import ConfigError, load_settings
from app.docker_runtime_ee import DockerRuntime, build_container_args
from app.errors_ee import DailyTimeReached, SandboxLimitReached, SandboxStillWaiting, SandboxUnavailable
from app import lifecycle_ee
from app.lifecycle_ee import EVICT_MIN_IDLE_S
from app.main_ee import create_app
from tests.conftest import KEY_A, TOKEN, FakeRuntime, exec_output, make_settings
from tests.test_capacity import Clock, context, gate_runs, make_manager, run, settle

AUTH = {"Authorization": f"Bearer {TOKEN}"}


def automation(tenant: str = "t1", user: str = "u1") -> dict:
    return {"tenant_id": tenant, "user_id": user}


@pytest.fixture
def clock():
    return Clock()


async def test_each_run_gets_its_own_offline_sandbox_that_is_removed_after_it(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock)
    first, _ = await manager.run_once(automation(), "print(1)", 5)
    second, _ = await manager.run_once(automation(), "print(2)", 5)
    assert first.stdout == "hi\n" and first.audit_entry["code"] == "print(1)"
    assert first.audit_entry["sandbox_id"] != second.audit_entry["sandbox_id"]
    assert len(runtime.offline) == 2 and runtime.removed == runtime.offline
    assert not manager.sessions and not runtime.containers


async def test_the_sandbox_is_removed_when_the_run_fails(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock)

    async def broken(*args, **_):
        raise RuntimeError("boom")

    runtime.run_python = broken
    with pytest.raises(SandboxUnavailable) as failed:
        await manager.run_once(automation(), "x", 5)
    assert failed.value.audit_entry["outcome"] == "error"
    assert not runtime.containers and manager._automation_queue.running == 0


async def test_the_sandbox_is_removed_when_the_caller_is_cancelled(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock)
    gate_runs(runtime)
    task = asyncio.create_task(manager.run_once(automation(), "x", 5))
    await settle()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not runtime.containers and manager._automation_queue.running == 0


async def test_a_full_automation_share_makes_the_next_run_wait_and_then_run(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, automation_max_running=1, automation_queue_wait_s=5)
    gate = gate_runs(runtime)
    first = asyncio.create_task(manager.run_once(automation("t1"), "a", 5))
    await settle()
    second = asyncio.create_task(manager.run_once(automation("t2"), "b", 5))
    await settle()
    assert not second.done() and "avintra_sandbox_automation_runs_waiting 1\n" in manager.metrics()
    gate.set()
    await asyncio.gather(first, second)
    assert not runtime.containers


@pytest.mark.parametrize("tenant", ["t1", "t2"])
async def test_a_run_past_the_waiting_time_is_refused_as_busy(runtime, audit, clock, tenant):
    manager = make_manager(
        runtime, audit, clock, automation_max_running=1 if tenant == "t2" else 2, automation_queue_wait_s=0
    )
    gate = gate_runs(runtime)
    held = asyncio.create_task(manager.run_once(automation("t1"), "a", 5))
    await settle()
    with pytest.raises(SandboxLimitReached) as refused:
        await manager.run_once(automation(tenant), "b", 5)
    assert refused.value.code == "limit_reached" and manager.refusals["automation_busy"] == 1
    gate.set()
    await held


async def test_a_call_that_cannot_start_yet_asks_to_be_repeated_until_the_waiting_time_is_up(
    runtime, audit, clock, monkeypatch
):
    monkeypatch.setattr(lifecycle_ee, "AUTOMATION_WAIT_SLICE_S", 0.01)
    manager = make_manager(runtime, audit, clock, automation_max_running=1, automation_queue_wait_s=60)
    gate = gate_runs(runtime)
    held = asyncio.create_task(manager.run_once(automation("t1"), "a", 5))
    await settle()
    with pytest.raises(SandboxStillWaiting):
        await manager.run_once(automation("t2"), "b", 5)
    assert not manager.refusals["automation_busy"] and len(runtime.offline) == 1
    with pytest.raises(SandboxLimitReached) as refused:
        await manager.run_once(automation("t2"), "b", 5, waited_s=60)
    assert refused.value.code == "limit_reached" and manager.refusals["automation_busy"] == 1
    gate.set()
    await held


async def test_a_run_that_has_waited_longer_goes_first(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, automation_max_running=1, automation_queue_wait_s=60)
    gate = gate_runs(runtime)
    held = asyncio.create_task(manager.run_once(automation("t1"), "a", 5))
    await settle()
    newer = asyncio.create_task(manager.run_once(automation("t2"), "newer", 5))
    await settle()
    older = asyncio.create_task(manager.run_once(automation("t3"), "older", 5, waited_s=30))
    await settle()
    finished = []
    newer.add_done_callback(lambda _: finished.append("newer"))
    older.add_done_callback(lambda _: finished.append("older"))
    gate.set()
    await asyncio.gather(held, newer, older)
    assert finished == ["older", "newer"]


async def test_a_run_waits_for_memory_and_is_refused_when_there_is_none(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock, available_memory=lambda: 0, automation_queue_wait_s=0)
    with pytest.raises(SandboxLimitReached):
        await manager.run_once(automation(), "x", 5)
    assert not runtime.created and manager._automation_queue.running == 0


async def test_automation_and_chat_never_use_each_others_capacity(runtime, audit, clock):
    manager = make_manager(
        runtime, audit, clock, max_live=1, max_running=1, automation_max_running=1, automation_queue_wait_s=0
    )
    await manager.create(KEY_A, context("u1"))
    clock.now += EVICT_MIN_IDLE_S + 1
    await manager.run_once(automation(), "a", 5)
    assert KEY_A in manager.sessions
    gate = gate_runs(runtime)
    held = asyncio.create_task(manager.run_once(automation(), "a", 5))
    await settle()
    chat = asyncio.create_task(run(manager, KEY_A))
    await settle()
    gate.set()
    await asyncio.gather(held, chat)


async def test_automation_has_its_own_daily_time_and_no_per_minute_limit(runtime, audit, clock):
    manager = make_manager(
        runtime, audit, clock, runs_per_minute=1, automation_workspace_daily_seconds=10
    )
    for _ in range(3):
        await manager.run_once(automation(), "a", 5)

    async def slow(*args, **_):
        clock.now += 11
        return exec_output()

    runtime.run_python = slow
    await manager.run_once(automation(), "a", 5)
    with pytest.raises(DailyTimeReached, match="automation code running time"):
        await manager.run_once(automation(), "a", 5)
    await manager.create(KEY_A, context("u1"))
    await run(manager, KEY_A)


async def test_the_route_runs_code_and_reports_the_wait():
    runtime = FakeRuntime()
    app = create_app(make_settings(), runtime)
    async with app.router.lifespan_context(app), AsyncClient(transport=ASGITransport(app=app), base_url="http://s") as http:
        body = {"context": automation(), "code": "print(1)", "timeout_s": 999}
        assert (await http.post("/v1/runs", json=body)).status_code == 401
        answer = await http.post("/v1/runs", json=body, headers=AUTH)
        assert answer.status_code == 200 and answer.json()["waited_ms"] >= 0 and answer.json()["audit_entry"]
        large = await http.post("/v1/runs", json={**body, "code": "x" * 200_001}, headers=AUTH)
        assert large.status_code == 413
    assert not runtime.containers


async def test_an_offline_sandbox_has_no_network_even_where_chat_has_one():
    configs = []

    class Containers:
        async def create(self, config, name):
            configs.append(config)
            raise OSError("stop here")

    class Docker:
        containers = Containers()

    settings = make_settings(network="sandbox-net", proxy_url="http://proxy:3128")
    with pytest.raises(SandboxUnavailable):
        await DockerRuntime(settings, Docker()).create(KEY_A, offline=True)
    config = configs[0]
    assert config["HostConfig"]["NetworkMode"] == "none" and config["NetworkDisabled"]
    assert not any("proxy" in item.lower() for item in config["Env"])
    assert build_container_args(settings)["HostConfig"]["NetworkMode"] == "sandbox-net"


def test_the_automation_waiting_time_is_bounded():
    with pytest.raises(ConfigError):
        load_settings({"SANDBOX_API_TOKEN": TOKEN, "SANDBOX_AUTOMATION_QUEUE_WAIT_S": "301"})


async def test_an_automation_run_records_no_file_names(runtime, audit, clock):
    manager = make_manager(runtime, audit, clock)
    runtime.new_outputs = [("acme-ltd.csv", 10)]
    report, _ = await manager.run_once(automation(), "x", 5)
    assert report.audit_entry["files"] == []
