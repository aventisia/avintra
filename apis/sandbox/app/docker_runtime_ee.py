import asyncio
import json
import posixpath
import re
import secrets
import uuid
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace

import aiodocker
import aiohttp

from app.config import Settings
from app.errors_ee import FileTooLarge, PathNotAllowed, SandboxUnavailable

SANDBOX_LABEL = "avintra.sandbox"
SESSION_LABEL = "avintra.session"
IMAGE_LABEL = "avintra.image"
WORKSPACE = "/workspace"
OUTPUTS = f"{WORKSPACE}/outputs"
RUN_DIR = f"{WORKSPACE}/.run"
RUN_MARKER = f"{RUN_DIR}/marker"
PACKAGE_DIR = f"{WORKSPACE}/.pylib"
CODE_USER = "10001:10001"
KEEPER_USER = "10002:10002"
MAX_PATH_LENGTH = 512
SIGNAL_EXIT_CODE_FLOOR = 128
TIMEOUT_EXIT_CODE = 137
SANDBOX_MEMORY_BYTES = 1024 * 1024 * 1024
MARKER_STATUS = rb"(\d{1,3})\n"
MARKER_STATUS_BYTES = 4

# IMPORTANT NOTE: python -I ignores PYTHONPATH and the user site, and does not put the script directory on sys.path,
# so a file planted next to the script cannot shadow a module; PACKAGE_DIR is added back for packages the code installed.
PYTHON_BOOTSTRAP = (
    f"import runpy, sys; sys.path.append('{PACKAGE_DIR}'); runpy.run_path(sys.argv[1], run_name='__main__')"
)

# IMPORTANT NOTE: the outcome file, not the printed output, carries `result` and the error, so that printing cannot
# change them and so that going over the output limit does not lose which of them it was.
AUTOMATION_BOOTSTRAP = f"""
import json, sys, traceback, types
sys.path.append('{PACKAGE_DIR}')
script, inputs_path, outcome_path, max_result = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
with open(inputs_path, 'rb') as file:
    inputs = json.load(file)
main = sys.modules['__main__'] = types.ModuleType('__main__')
main.__file__, main.inputs, sys.argv = script, inputs, [script]

def report(key, value):
    with open(outcome_path, 'wb') as file:
        file.write(b'{{"' + key + b'": ' + value + b'}}')

def fail(message):
    report(b'error', json.dumps(message[:65536]).encode())
    sys.exit(1)

def numpy_scalar(value):
    if type(value).__module__ == 'numpy' and getattr(value, 'ndim', None) == 0:
        return value.item()
    raise TypeError(type(value).__name__)

try:
    with open(script, 'rb') as file:
        exec(compile(file.read(), script, 'exec'), main.__dict__)
except SystemExit as stop:
    if stop.code not in (None, 0):
        raise
except BaseException as error:
    lines = [frame.lineno for frame in traceback.extract_tb(error.__traceback__) if frame.filename == script]
    if isinstance(error, SyntaxError) and error.filename == script:
        lines.append(error.lineno)
    summary = ''.join(traceback.format_exception_only(type(error), error)).strip()
    trace = ''.join(traceback.format_exception(type(error), error, error.__traceback__.tb_next))
    fail((f'Line {{lines[-1]}}: ' if lines else '') + summary + chr(10) + chr(10) + trace)

if 'result' in main.__dict__:
    try:
        encoded = json.dumps(main.__dict__['result'], ensure_ascii=False, allow_nan=False, default=numpy_scalar).encode()
    except (TypeError, ValueError, RecursionError) as error:
        fail(f'result is not plain data ({{error}}). Use text, numbers, yes/no, lists or named fields.')
    if len(encoded) > max_result:
        fail(f'The Result is over the {{max_result // 1024}} KB limit.')
    report(b'result', encoded)
"""

# IMPORTANT NOTE: the kept interpreter reads its next run from stdin, so the code it runs gets /dev/null as stdin.
# Each run ends with a marker holding a per-run nonce on both streams, which is how its output is told apart.
KERNEL_BOOTSTRAP = f"""
import importlib, os, sys, traceback, types
sys.path.append('{PACKAGE_DIR}')
control = os.fdopen(os.dup(0), 'rb')
os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
main = sys.modules['__main__'] = types.ModuleType('__main__')
while line := control.readline():
    nonce, path = line.decode().split()
    status = 0
    sys.argv, main.__file__ = [path], path
    importlib.invalidate_caches()
    try:
        with open(path, 'rb') as source:
            program = compile(source.read(), path, 'exec')
        exec(program, main.__dict__)
    except SystemExit as stop:
        if isinstance(stop.code, int):
            status = stop.code & 0xFF
        elif stop.code is not None:
            status = 1
            print(stop.code, file=sys.stderr)
    except BaseException as error:
        status = 1
        traceback.print_exception(type(error), error, error.__traceback__.tb_next)
    sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
    for stream, descriptor in ((sys.stdout, 1), (sys.stderr, 2)):
        try:
            stream.flush()
        except (OSError, ValueError):
            pass
        os.write(descriptor, f'\\0{{nonce}} {{status}}\\n'.encode())
"""

CLEAR_WORKSPACE_SCRIPT = (
    f"find {WORKSPACE} -mindepth 1 -maxdepth 1 -exec rm -rf -- {{}} + "
    "&& find /tmp /dev/shm -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +"
)

TMPFS_MOUNTS = {
    "/tmp": "size=128m,noexec,nosuid",
    WORKSPACE: f"size=256m,nosuid,uid={CODE_USER.split(':')[0]},gid={CODE_USER.split(':')[1]},mode=0700",
}


# IMPORTANT NOTE: the only place a sandbox container is described; no caller input may reach it.
def build_container_args(settings: Settings) -> dict:
    environment = {
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "MPLCONFIGDIR": "/tmp/mpl",
        "MPLBACKEND": "Agg",
    }
    if settings.uses_proxy:
        environment.update(
            {
                "HTTP_PROXY": settings.proxy_url,
                "HTTPS_PROXY": settings.proxy_url,
                "http_proxy": settings.proxy_url,
                "https_proxy": settings.proxy_url,
                "NO_PROXY": "",
                "PIP_TARGET": PACKAGE_DIR,
                "PIP_NO_CACHE_DIR": "1",
                "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            }
        )

    host_config = {
        "Runtime": settings.runtime,
        "NetworkMode": settings.network,
        "ReadonlyRootfs": True,
        "Memory": SANDBOX_MEMORY_BYTES,
        "MemorySwap": SANDBOX_MEMORY_BYTES,
        "NanoCpus": 1_000_000_000,
        "PidsLimit": 256,
        "CapDrop": ["ALL"],
        "SecurityOpt": ["no-new-privileges"],
        "Init": True,
        "Privileged": False,
        "PublishAllPorts": False,
        "AutoRemove": False,
        "RestartPolicy": {"Name": "no"},
        "Tmpfs": dict(TMPFS_MOUNTS),
        "Ulimits": [
            {"Name": "nofile", "Soft": 1024, "Hard": 1024},
            {"Name": "core", "Soft": 0, "Hard": 0},
        ],
    }
    if settings.cgroup_parent:
        host_config["CgroupParent"] = settings.cgroup_parent
    if not settings.uses_proxy:
        host_config["Dns"] = []

    return {
        "Image": settings.image,
        "Cmd": ["sleep", "infinity"],
        # IMPORTANT NOTE: the keeper process runs as another uid than the code, so the cleanup `kill -9 -1` after a
        # timeout, which kills every process of the code's uid, never stops the container.
        "User": KEEPER_USER,
        "WorkingDir": "/",
        "Env": [f"{key}={value}" for key, value in environment.items()],
        "NetworkDisabled": settings.network == "none",
        "Labels": {SANDBOX_LABEL: "1", IMAGE_LABEL: settings.image},
        "HostConfig": host_config,
    }


def normalize_workspace_path(path: str) -> str:
    if not isinstance(path, str) or not path or "\x00" in path or "\\" in path or len(path) > MAX_PATH_LENGTH:
        raise PathNotAllowed("path is empty, too long or has forbidden characters")
    if ".." in path.split("/"):
        raise PathNotAllowed("path must not contain ..")
    absolute = path if path.startswith("/") else f"{WORKSPACE}/{path}"
    normalized = posixpath.normpath(absolute)
    if not normalized.startswith(f"{WORKSPACE}/"):
        raise PathNotAllowed("path must be inside /workspace")
    if normalized == RUN_DIR or normalized.startswith(f"{RUN_DIR}/"):
        raise PathNotAllowed("path is reserved")
    return normalized


@dataclass
class CappedBuffer:
    limit: int
    data: bytearray = field(default_factory=bytearray)
    truncated: bool = False

    def add(self, chunk: bytes) -> None:
        room = self.limit - len(self.data)
        if room > 0:
            self.data.extend(chunk[:room])
        if len(chunk) > max(room, 0):
            self.truncated = True


@dataclass
class FramedStream:
    """One output stream of a run in the kept interpreter: what comes before the run's end marker."""

    marker: bytes
    buffer: CappedBuffer
    pending: bytearray = field(default_factory=bytearray)
    status: int | None = None

    def add(self, chunk: bytes) -> None:
        # IMPORTANT NOTE: the code can read the run's nonce and print the marker itself, so only a well-formed status
        # counts, and nothing may make this hold more than a marker's length of output.
        if self.status is not None:
            return
        self.pending.extend(chunk)
        end = re.search(re.escape(self.marker) + MARKER_STATUS, self.pending)
        if end:
            self.status = int(end[1])
            safe = end.start()
        else:
            safe = len(self.pending) - len(self.marker) - MARKER_STATUS_BYTES + 1
        if safe > 0:
            self.buffer.add(bytes(self.pending[:safe]))
            del self.pending[:safe]

    def output(self) -> bytes:
        if self.status is None:
            self.buffer.add(bytes(self.pending))
            self.pending.clear()
        return bytes(self.buffer.data)


@dataclass(frozen=True)
class Kernel:
    execution: object
    stream: object


@dataclass(frozen=True)
class ExecOutput:
    stdout: bytes
    stderr: bytes
    stdout_truncated: bool
    stderr_truncated: bool
    exit_code: int | None
    output_limit_hit: bool = False
    outcome: bytes | None = None


@dataclass(frozen=True)
class SandboxInfo:
    container_id: str
    session_key: str
    created_at: float
    running: bool


@dataclass(frozen=True)
class ContainerState:
    running: bool
    oom_killed: bool


@contextmanager
def docker_errors():
    try:
        yield
    except (aiodocker.exceptions.DockerError, aiohttp.ClientError, OSError) as error:
        raise SandboxUnavailable(f"docker: {error}") from error


class DockerRuntime:
    def __init__(self, settings: Settings, docker: aiodocker.Docker | None = None) -> None:
        self._settings = settings
        self._docker = docker or aiodocker.Docker(url=settings.docker_host)
        self._kernels: dict[str, Kernel] = {}

    async def close(self) -> None:
        for container_id in list(self._kernels):
            await self._close_kernel(container_id)
        await self._docker.close()

    async def available_runtimes(self) -> list[str]:
        with docker_errors():
            info = await self._docker.system.info()
        return list((info.get("Runtimes") or {}).keys())

    async def create(self, session_key: str, *, offline: bool = False) -> str:
        config = build_container_args(replace(self._settings, network="none") if offline else self._settings)
        config["Labels"][SESSION_LABEL] = session_key
        with docker_errors():
            container = await self._docker.containers.create(config, name=f"avintra-sbx-{uuid.uuid4().hex[:12]}")
            try:
                await container.start()
            except BaseException:
                await container.delete(force=True)
                raise
        return container.id

    async def list_sandboxes(self) -> list[SandboxInfo]:
        with docker_errors():
            containers = await self._docker.containers.list(
                all=True, filters=json.dumps({"label": [f"{SANDBOX_LABEL}=1"]})
            )
        return [
            SandboxInfo(
                container_id=container.id,
                session_key=(container["Labels"] or {}).get(SESSION_LABEL, ""),
                created_at=float(container["Created"]),
                running=container["State"] == "running",
            )
            for container in containers
        ]

    async def state(self, container_id: str) -> ContainerState:
        try:
            with docker_errors():
                shown = await self._docker.containers.container(container_id).show()
        except SandboxUnavailable:
            return ContainerState(running=False, oom_killed=False)
        state = shown.get("State") or {}
        return ContainerState(running=bool(state.get("Running")), oom_killed=bool(state.get("OOMKilled")))

    async def remove(self, container_id: str) -> None:
        await self._close_kernel(container_id)
        try:
            with docker_errors():
                await self._docker.containers.container(container_id).delete(force=True)
        except SandboxUnavailable as error:
            if "No such container" not in str(error):
                raise

    async def run_python(
        self,
        container_id: str,
        code: str,
        timeout_s: int,
        run_number: int,
        *,
        keep: bool = False,
        inputs_json: str | None = None,
    ) -> ExecOutput:
        script_path = f"{RUN_DIR}/{run_number}.py"
        code_bytes = code.encode("utf-8")
        prepare = (
            f'mkdir -p {RUN_DIR} {OUTPUTS} {WORKSPACE}/inputs && rm -f {RUN_DIR}/*.py && touch {RUN_MARKER} '
            f'&& head -c "$1" > "$2"'
        )
        written = await self._exec(container_id, ["sh", "-c", prepare, "sh", str(len(code_bytes)), script_path], stdin=code_bytes)
        if written.exit_code != 0:
            raise SandboxUnavailable("could not place the code in the sandbox")
        if keep:
            return await self._run_in_kernel(container_id, script_path, timeout_s)
        python = ["timeout", "-s", "KILL", str(timeout_s), "python", "-I", "-u", "-c"]
        if inputs_json is None:
            command = [*python, PYTHON_BOOTSTRAP, script_path]
        else:
            inputs_path, outcome_path = f"{RUN_DIR}/{run_number}.inputs.json", f"{RUN_DIR}/{run_number}.outcome.json"
            await self._place_inputs(container_id, inputs_path, inputs_json)
            max_result = str(self._settings.max_result_bytes)
            command = [*python, AUTOMATION_BOOTSTRAP, script_path, inputs_path, outcome_path, max_result]
        output = await self._exec(container_id, command, max_output=self._settings.max_output_bytes, stop_at_limit=True)
        if output.output_limit_hit:
            with suppress(SandboxUnavailable):
                await self.kill_code_processes(container_id)
        elif inputs_json is not None and output.exit_code not in (TIMEOUT_EXIT_CODE, None):
            output = replace(output, outcome=await self._read_outcome(container_id, outcome_path))
        return output

    async def _place_inputs(self, container_id: str, path: str, inputs_json: str) -> None:
        data = inputs_json.encode("utf-8")
        command = ["sh", "-c", 'head -c "$1" > "$2"', "sh", str(len(data)), path]
        if (await self._exec(container_id, command, stdin=data)).exit_code != 0:
            raise SandboxUnavailable("could not place the inputs in the sandbox")

    async def _read_outcome(self, container_id: str, path: str) -> bytes | None:
        # IMPORTANT NOTE: room for an error message with every character escaped, which outgrows the Result limit.
        limit = max(self._settings.max_result_bytes, 6 * 65536) + 1024
        script = 'test -f "$1" && test ! -L "$1" && head -c "$2" -- "$1"'
        read = await self._exec(container_id, ["sh", "-c", script, "sh", path, str(limit)], max_output=limit)
        return read.stdout if read.exit_code == 0 else None

    async def has_variables(self, container_id: str) -> bool:
        """Whether the sandbox's kept interpreter is still alive."""
        kernel = self._kernels.get(container_id)
        if kernel is None:
            return False
        try:
            with docker_errors():
                running = (await kernel.execution.inspect()).get("Running")
        except SandboxUnavailable:
            running = False
        if not running:
            await self._close_kernel(container_id)
        return bool(running)

    async def _run_in_kernel(self, container_id: str, script_path: str, timeout_s: int) -> ExecOutput:
        nonce = secrets.token_hex(16)
        limit = self._settings.max_output_bytes
        stdout = FramedStream(f"\0{nonce} ".encode(), CappedBuffer(limit))
        stderr = FramedStream(f"\0{nonce} ".encode(), CappedBuffer(limit))
        limit_hit = timed_out = finished = False
        kernel = None
        try:
            async with asyncio.timeout(timeout_s):
                with docker_errors():
                    kernel = self._kernels.get(container_id) or await self._start_kernel(container_id)
                    await kernel.stream.write_in(f"{nonce} {script_path}\n".encode())
                    while stdout.status is None or stderr.status is None:
                        message = await kernel.stream.read_out()
                        if message is None:
                            break
                        (stdout if message.stream == 1 else stderr).add(message.data)
                        if stdout.buffer.truncated or stderr.buffer.truncated:
                            limit_hit = True
                            break
            finished = stdout.status is not None and stderr.status is not None and not limit_hit
        except TimeoutError:
            timed_out = True
        finally:
            # IMPORTANT NOTE: an interpreter whose run did not end cleanly would mix its output into the next run.
            if not finished:
                with suppress(SandboxUnavailable):
                    if timed_out or limit_hit:
                        await self.kill_code_processes(container_id)
                    else:
                        await self._close_kernel(container_id)
        if limit_hit:
            exit_code = None
        elif timed_out:
            exit_code = TIMEOUT_EXIT_CODE
        elif finished:
            exit_code = stdout.status
        else:
            exit_code = None
            with suppress(SandboxUnavailable), docker_errors():
                exit_code = await self._exit_code(kernel.execution)
        return ExecOutput(
            stdout.output(), stderr.output(), stdout.buffer.truncated, stderr.buffer.truncated, exit_code, limit_hit
        )

    async def _start_kernel(self, container_id: str) -> Kernel:
        container = self._docker.containers.container(container_id)
        execution = await container.exec(
            cmd=["python", "-I", "-u", "-c", KERNEL_BOOTSTRAP], stdin=True, user=CODE_USER, workdir=WORKSPACE
        )
        kernel = Kernel(execution, execution.start(detach=False))
        self._kernels[container_id] = kernel
        return kernel

    async def _close_kernel(self, container_id: str) -> None:
        kernel = self._kernels.pop(container_id, None)
        if kernel is not None:
            with suppress(SandboxUnavailable), docker_errors():
                await kernel.stream.close()

    async def list_new_outputs(self, container_id: str) -> list[tuple[str, int]]:
        command = ["find", OUTPUTS, "-type", "f", "-newer", RUN_MARKER, "-printf", "%P\\0%s\\0"]
        found = await self._exec(container_id, command, max_output=64 * 1024)
        # IMPORTANT NOTE: when the sandbox dies under a run (memory or process limit), gVisor answers every exec with exit
        # code 128 for about 100 ms while Docker still lists the container as running, so a listing that cannot run is
        # the only sign of the death at that moment.
        if found.exit_code is None or found.exit_code >= SIGNAL_EXIT_CODE_FLOOR:
            raise SandboxUnavailable("the sandbox stopped answering")
        fields = found.stdout.split(b"\x00")
        pairs = zip(fields[0::2], fields[1::2])
        files = [(name.decode("utf-8", "replace"), int(size)) for name, size in pairs if name and size.isdigit()]
        return files[: self._settings.max_output_files]

    async def kill_code_processes(self, container_id: str) -> None:
        await self._close_kernel(container_id)
        await self._exec(container_id, ["sh", "-c", "kill -9 -1"])

    async def clear_workspace(self, container_id: str) -> None:
        await self.kill_code_processes(container_id)
        cleared = await self._exec(container_id, ["sh", "-c", CLEAR_WORKSPACE_SCRIPT])
        if cleared.exit_code != 0:
            raise SandboxUnavailable("could not clear the workspace")

    async def write_file(self, container_id: str, path: str, data: bytes) -> None:
        target = normalize_workspace_path(path)
        if len(data) > self._settings.max_file_bytes:
            raise FileTooLarge(f"file is larger than {self._settings.max_file_bytes} bytes")
        script = 'mkdir -p "$(dirname "$2")" && head -c "$1" > "$2"'
        written = await self._exec(container_id, ["sh", "-c", script, "sh", str(len(data)), target], stdin=data)
        if written.exit_code != 0:
            raise SandboxUnavailable("could not write the file in the sandbox")

    async def read_file(self, container_id: str, path: str, max_bytes: int) -> bytes:
        source = normalize_workspace_path(path)
        limit = min(max_bytes, self._settings.max_file_bytes)
        script = 'test -f "$1" && test ! -L "$1" && head -c "$2" -- "$1"'
        read = await self._exec(container_id, ["sh", "-c", script, "sh", source, str(limit + 1)], max_output=limit + 1)
        if read.exit_code != 0:
            raise PathNotAllowed("not a regular file")
        if len(read.stdout) > limit:
            raise FileTooLarge(f"file is larger than {limit} bytes")
        return read.stdout

    async def _exec(
        self,
        container_id: str,
        command: list[str],
        *,
        stdin: bytes | None = None,
        max_output: int = 64 * 1024,
        stop_at_limit: bool = False,
    ) -> ExecOutput:
        stdout, stderr = CappedBuffer(max_output), CappedBuffer(max_output)
        limit_hit = False
        with docker_errors():
            container = self._docker.containers.container(container_id)
            execution = await container.exec(
                cmd=command, stdin=stdin is not None, user=CODE_USER, workdir=WORKSPACE
            )
            async with execution.start(detach=False) as stream:
                if stdin is not None:
                    await stream.write_in(stdin)
                while (message := await stream.read_out()) is not None:
                    (stdout if message.stream == 1 else stderr).add(message.data)
                    if stop_at_limit and (stdout.truncated or stderr.truncated):
                        limit_hit = True
                        break
            exit_code = None if limit_hit else await self._exit_code(execution)
        return ExecOutput(bytes(stdout.data), bytes(stderr.data), stdout.truncated, stderr.truncated, exit_code, limit_hit)

    @staticmethod
    async def _exit_code(execution) -> int | None:
        for _ in range(20):
            info = await execution.inspect()
            if not info.get("Running"):
                return info.get("ExitCode")
            await asyncio.sleep(0.05)
        return None
