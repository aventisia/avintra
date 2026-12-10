import pytest

from app.docker_runtime_ee import PYTHON_BOOTSTRAP, CappedBuffer, DockerRuntime
from app.errors_ee import FileTooLarge, PathNotAllowed, SandboxUnavailable
from tests.conftest import exec_output, make_settings


class ScriptedRuntime(DockerRuntime):
    def __init__(self, outputs):
        super().__init__(make_settings(), docker=object())
        self.calls = []
        self._outputs = list(outputs)

    async def _exec(self, container_id, command, *, stdin=None, max_output=64 * 1024):
        self.calls.append({"command": command, "stdin": stdin, "max_output": max_output})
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
