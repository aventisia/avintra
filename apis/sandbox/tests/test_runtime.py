import subprocess
from types import SimpleNamespace

import pytest

from app.docker_runtime_ee import (
    CLEAR_WORKSPACE_SCRIPT,
    PYTHON_BOOTSTRAP,
    CappedBuffer,
    DockerRuntime,
    FramedStream,
)
from app.errors_ee import FileTooLarge, PathNotAllowed, SandboxUnavailable
from tests.conftest import exec_output, make_settings


class ScriptedRuntime(DockerRuntime):
    def __init__(self, outputs):
        super().__init__(make_settings(), docker=object())
        self.calls = []
        self._outputs = list(outputs)

    async def _exec(self, container_id, command, *, stdin=None, max_output=64 * 1024, stop_at_limit=False):
        self.calls.append({"command": command, "stdin": stdin, "max_output": max_output, "stop_at_limit": stop_at_limit})
        return self._outputs.pop(0)


def test_capped_buffer_keeps_the_limit_and_flags_truncation():
    buffer = CappedBuffer(5)
    buffer.add(b"abc")
    buffer.add(b"defgh")
    buffer.add(b"zzz")
    assert bytes(buffer.data) == b"abcde" and buffer.truncated


async def test_run_python_sends_code_on_stdin_and_runs_it_isolated_with_a_hard_timeout():
    runtime = ScriptedRuntime([exec_output(), exec_output(stdout=b"3\n")])
    result = await runtime.run_python("cid", "print(1+2)", 30, 4)
    write, run = runtime.calls
    assert write["stdin"] == b"print(1+2)" and write["command"][-2:] == ["10", "/workspace/.run/4.py"]
    assert run["command"][:5] == ["timeout", "-s", "KILL", "30", "python"]
    assert "-I" in run["command"] and PYTHON_BOOTSTRAP in run["command"] and run["command"][-1] == "/workspace/.run/4.py"
    assert result.stdout == b"3\n" and run["max_output"] == 64 * 1024


async def test_run_python_stops_reading_at_the_cap_and_kills_what_is_still_running():
    runtime = ScriptedRuntime([exec_output(), exec_output(stdout=b"x", stdout_truncated=True, output_limit_hit=True), exec_output()])
    result = await runtime.run_python("cid", "while 1: print('x' * 99)", 30, 1)
    write, run, kill = runtime.calls
    assert run["stop_at_limit"] and not write["stop_at_limit"]
    assert result.output_limit_hit and kill["command"] == ["sh", "-c", "kill -9 -1"]


async def test_run_python_still_returns_the_capped_output_when_the_kill_fails():
    class KillFails(ScriptedRuntime):
        async def kill_code_processes(self, container_id):
            raise SandboxUnavailable("docker is not answering")

    runtime = KillFails([exec_output(), exec_output(stdout=b"x", stdout_truncated=True, output_limit_hit=True)])
    result = await runtime.run_python("cid", "while 1: print('x' * 99)", 30, 1)
    assert result.output_limit_hit and result.stdout == b"x"


async def test_run_python_kills_nothing_when_the_output_fits():
    runtime = ScriptedRuntime([exec_output(), exec_output(stdout=b"3\n")])
    await runtime.run_python("cid", "print(3)", 30, 1)
    assert len(runtime.calls) == 2


async def test_clear_workspace_stops_the_code_before_it_wipes():
    runtime = ScriptedRuntime([exec_output(), exec_output()])
    await runtime.clear_workspace("cid")
    kill, wipe = runtime.calls
    assert kill["command"] == ["sh", "-c", "kill -9 -1"]
    assert wipe["command"] == ["sh", "-c", CLEAR_WORKSPACE_SCRIPT]


async def test_clear_workspace_fails_when_the_wipe_fails():
    runtime = ScriptedRuntime([exec_output(), exec_output(exit_code=1)])
    with pytest.raises(SandboxUnavailable):
        await runtime.clear_workspace("cid")


def test_the_wipe_script_empties_workspace_tmp_and_shared_memory_including_installed_packages(tmp_path):
    workspace, scratch, shared = tmp_path / "box" / "workspace", tmp_path / "scratch", tmp_path / "shm"
    for folder in ("inputs", "outputs/nested", ".run", ".cache", ".pylib/pandas"):
        (workspace / folder).mkdir(parents=True)
    (scratch / "mpl").mkdir(parents=True)
    shared.mkdir()
    for name in ("inputs/a.csv", "outputs/nested/b.png", ".run/1.py", ".cache/x", ".hidden", "plain.txt", ".pylib/pandas/mod.py"):
        (workspace / name).write_text("data")
    (scratch / "mpl" / "font.cache").write_text("data")
    (shared / "psm_segment").write_text("data")
    script = CLEAR_WORKSPACE_SCRIPT.replace("find /tmp /dev/shm ", f"find {scratch} {shared} ").replace("/workspace", str(workspace))
    assert " /tmp " not in script and "/dev/shm" not in script
    done = subprocess.run(["sh", "-c", script], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert workspace.is_dir() and list(workspace.iterdir()) == []
    assert list(scratch.iterdir()) == [] and scratch.is_dir()
    assert list(shared.iterdir()) == [] and shared.is_dir()


async def test_run_python_fails_when_the_code_cannot_be_placed():
    runtime = ScriptedRuntime([exec_output(exit_code=1)])
    with pytest.raises(SandboxUnavailable):
        await runtime.run_python("cid", "x", 5, 1)


async def test_new_outputs_are_parsed_from_nul_separated_find_output():
    runtime = ScriptedRuntime([exec_output(stdout=b"chart.png\x001234\x00sub/a b.csv\x0010\x00")])
    assert await runtime.list_new_outputs("cid") == [("chart.png", 1234), ("sub/a b.csv", 10)]


@pytest.mark.parametrize("exit_code", [128, 137, None])
async def test_a_listing_that_cannot_run_means_the_sandbox_stopped_answering(exit_code):
    runtime = ScriptedRuntime([exec_output(exit_code=exit_code)])
    with pytest.raises(SandboxUnavailable):
        await runtime.list_new_outputs("cid")


async def test_a_listing_that_finds_nothing_or_fails_normally_is_not_an_error():
    runtime = ScriptedRuntime([exec_output(exit_code=1)])
    assert await runtime.list_new_outputs("cid") == []


async def test_read_file_rejects_other_than_regular_files_and_paths_outside_workspace():
    runtime = ScriptedRuntime([exec_output(exit_code=1)])
    with pytest.raises(PathNotAllowed):
        await runtime.read_file("cid", "outputs/link", 100)
    with pytest.raises(PathNotAllowed):
        await runtime.read_file("cid", "/etc/passwd", 100)


async def test_read_file_flags_a_file_over_the_limit():
    runtime = ScriptedRuntime([exec_output(stdout=b"x" * 11)])
    with pytest.raises(FileTooLarge):
        await runtime.read_file("cid", "outputs/big.bin", 10)


async def test_write_file_refuses_oversized_data_and_bad_paths():
    runtime = ScriptedRuntime([])
    with pytest.raises(FileTooLarge):
        await runtime.write_file("cid", "inputs/a", b"x" * (10 * 1024 * 1024 + 1))
    with pytest.raises(PathNotAllowed):
        await runtime.write_file("cid", "../a", b"x")
    assert runtime.calls == []


class FakeStream:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.read = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def write_in(self, data):
        pass

    async def read_out(self):
        if not self.chunks:
            return None
        self.read += 1
        return SimpleNamespace(stream=1, data=self.chunks.pop(0))


def docker_streaming(stream, exit_code=0):
    class Execution:
        def start(self, detach=False):
            return stream

        async def inspect(self):
            return {"Running": False, "ExitCode": exit_code}

    class Container:
        async def exec(self, **kwargs):
            return Execution()

    return SimpleNamespace(containers=SimpleNamespace(container=lambda container_id: Container()))


async def test_exec_stops_draining_a_stream_that_passed_the_cap():
    stream = FakeStream([b"x" * 40] * 1000)
    runtime = DockerRuntime(make_settings(), docker=docker_streaming(stream))
    result = await runtime._exec("cid", ["python"], max_output=100, stop_at_limit=True)
    assert result.output_limit_hit and result.stdout_truncated and len(result.stdout) == 100
    assert result.exit_code is None and stream.read == 3


async def test_exec_drains_everything_unless_told_to_stop_at_the_cap():
    stream = FakeStream([b"x" * 40] * 10)
    runtime = DockerRuntime(make_settings(), docker=docker_streaming(stream))
    result = await runtime._exec("cid", ["find"], max_output=100)
    assert not result.output_limit_hit and result.stdout_truncated and stream.read == 10


def test_a_run_marker_split_across_chunks_is_found_and_never_shown():
    marker = b"\x00n0nce "
    stream = FramedStream(marker, CappedBuffer(100))
    for chunk in (b"hel", b"lo\x00n0", b"nce ", b"3", b"\nleft over"):
        stream.add(chunk)
    assert stream.status == 3 and stream.output() == b"hello"


@pytest.mark.parametrize("status", [b"x", b"10000000000", b"-1", b""])
def test_a_marker_the_code_printed_cannot_grow_the_service_or_fake_a_status(status):
    marker = b"\x00n0nce "
    stream = FramedStream(marker, CappedBuffer(1000))
    stream.add(marker + status + b"\n")
    for _ in range(100):
        stream.add(b"y" * 100)
    assert stream.status is None and len(stream.pending) < len(marker) + 4 and stream.buffer.truncated


def test_output_after_the_run_marker_is_dropped():
    marker = b"\x00n0nce "
    stream = FramedStream(marker, CappedBuffer(1000))
    stream.add(b"a" + marker + b"0\n")
    for _ in range(100):
        stream.add(b"y" * 100)
    assert stream.status == 0 and stream.output() == b"a" and len(stream.pending) < len(marker) + 4


def test_a_stream_that_ends_without_its_marker_keeps_all_it_printed():
    stream = FramedStream(b"\x00n0nce ", CappedBuffer(100))
    stream.add(b"died half way")
    assert stream.status is None and stream.output() == b"died half way"
