import dataclasses

import pytest

from app.audit_ee import AuditLog
from app.config import Settings
from app.docker_runtime_ee import ContainerState, ExecOutput, SandboxInfo
from app.errors_ee import SandboxUnavailable

KEY_A = "a" * 64
KEY_B = "b" * 64
TOKEN = "t" * 32


def make_settings(**overrides) -> Settings:
    values = dict(
        env="local",
        api_token=TOKEN,
        image="avintra-sandbox:test",
        runtime="runsc",
        max_live=2,
        idle_ttl_s=180,
        max_lifetime_s=14400,
        cgroup_parent="avintra-sandbox.slice",
        network="none",
        proxy_url="",
        docker_host="unix:///nonexistent",
        queue_wait_s=0,
    )
    values.update(overrides)
    return Settings(**values)


class FakeRuntime:
    def __init__(self) -> None:
        self.containers: dict[str, dict] = {}
        self.removed: list[str] = []
        self.next_output = ExecOutput(b"hi\n", b"", False, False, 0)
        self.new_outputs: list[tuple[str, int]] = []
        self.states: dict[str, ContainerState] = {}
        self.fail_create = False
        self.killed: list[str] = []
        self.cleared: list[str] = []
        self.fail_clear = False
        self.files: dict[tuple[str, str], bytes] = {}
        self.hang = False
        self.created = 0
        self.offline: list[str] = []
        self.kernels: set[str] = set()
        self.inputs: list[str] = []

    async def create(self, session_key, *, offline=False):
        if self.fail_create:
            raise SandboxUnavailable("docker down")
        self.created += 1
        container_id = f"c{self.created:011d}" + "0" * 52
        self.containers[container_id] = {"session_key": session_key}
        if offline:
            self.offline.append(container_id)
        return container_id

    async def list_sandboxes(self):
        return [
            SandboxInfo(cid, info["session_key"], info.get("created", 0.0), info.get("running", True))
            for cid, info in self.containers.items()
        ]

    async def state(self, container_id):
        return self.states.get(container_id, ContainerState(running=container_id in self.containers, oom_killed=False))

    async def remove(self, container_id):
        self.kernels.discard(container_id)
        self.containers.pop(container_id, None)
        self.removed.append(container_id)

    async def has_variables(self, container_id):
        return container_id in self.kernels

    async def run_python(self, container_id, code, timeout_s, run_number, *, keep=False, inputs_json=None):
        if inputs_json is not None:
            self.inputs.append(inputs_json)
        if keep:
            self.kernels.add(container_id)
        if self.hang:
            import asyncio

            await asyncio.sleep(3600)
        return self.next_output

    async def list_new_outputs(self, container_id):
        return self.new_outputs

    async def kill_code_processes(self, container_id):
        self.kernels.discard(container_id)
        self.killed.append(container_id)

    async def clear_workspace(self, container_id):
        if self.fail_clear:
            raise SandboxUnavailable("could not clear the workspace")
        self.kernels.discard(container_id)
        self.cleared.append(container_id)
        for key in [key for key in self.files if key[0] == container_id]:
            del self.files[key]

    async def write_file(self, container_id, path, data):
        self.files[(container_id, path)] = data

    async def read_file(self, container_id, path, max_bytes):
        return self.files[(container_id, path)]

    async def available_runtimes(self):
        return ["runc", "runsc"]

    async def close(self):
        pass


@pytest.fixture(autouse=True)
def unknown_host_memory(monkeypatch):
    monkeypatch.setattr("app.lifecycle_ee.host_available_memory", lambda: None)


@pytest.fixture
def settings():
    return make_settings()


@pytest.fixture
def runtime():
    return FakeRuntime()


@pytest.fixture
def audit():
    return AuditLog(20_000)


def exec_output(**changes) -> ExecOutput:
    return dataclasses.replace(ExecOutput(b"", b"", False, False, 0), **changes)
