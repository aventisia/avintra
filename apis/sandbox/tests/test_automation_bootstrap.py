import json
import subprocess
import sys

import pytest

from app.docker_runtime_ee import AUTOMATION_BOOTSTRAP, ExecOutput
from app.lifecycle_ee import read_outcome
from tests.conftest import exec_output
from tests.test_runtime import ScriptedRuntime

LIMIT = 256 * 1024


def run(tmp_path, code: str, inputs: dict | None = None):
    script, inputs_path, outcome_path = tmp_path / "1.py", tmp_path / "1.inputs.json", tmp_path / "1.outcome.json"
    script.write_text(code, encoding="utf-8")
    inputs_path.write_text(json.dumps(inputs or {}), encoding="utf-8")
    command = [sys.executable, "-I", "-c", AUTOMATION_BOOTSTRAP, str(script), str(inputs_path), str(outcome_path), str(LIMIT)]
    process = subprocess.run(command, capture_output=True, text=True, timeout=30)
    outcome = read_outcome(outcome_path.read_bytes(), LIMIT) if outcome_path.exists() else (None, None)
    return process, *outcome


def test_inputs_reach_the_script_unchanged_and_never_run(tmp_path):
    hostile = "\"'\n{{Value}} __import__('os').system('echo pwned') \\"
    process, result, error = run(tmp_path, "result = [inputs['mail'], inputs['rows']]", {"mail": hostile, "rows": [1, "a", None]})
    assert process.returncode == 0 and error is None and process.stdout == ""
    assert json.loads(result) == [hostile, [1, "a", None]]


def test_double_braces_in_the_code_run_as_written(tmp_path):
    process, result, _ = run(tmp_path, "name = 'x'\nresult = f'{{{name}}}' + '{{Value}}'\nprint({{1: 2}.popitem()} if False else 'ok')")
    assert process.returncode == 0 and json.loads(result) == "{x}{{Value}}" and process.stdout == "ok\n"


def test_a_script_that_never_assigns_result_leaves_it_empty(tmp_path):
    process, result, error = run(tmp_path, "print('hello')")
    assert (process.returncode, result, error, process.stdout) == (0, None, None, "hello\n")


def test_a_warning_alone_does_not_fail(tmp_path):
    process, result, error = run(tmp_path, "import warnings\nwarnings.warn('careful')\nresult = 1")
    assert process.returncode == 0 and error is None and result == "1" and "careful" in process.stderr


@pytest.mark.parametrize(
    ("code", "line", "name"),
    [
        ("x = 1\ny = x / 0", "Line 2: ", "ZeroDivisionError"),
        ("def f():\n    raise ValueError('bad\\nvalue')\n\nf()", "Line 2: ", "ValueError"),
        ("a = 1\nif a\n    pass", "Line 2: ", "SyntaxError"),
    ],
)
def test_a_failing_script_reports_its_line_first_and_the_traceback(tmp_path, code, line, name):
    process, result, error = run(tmp_path, code)
    assert process.returncode == 1 and result is None
    assert error.startswith(line) and name in error and "1.py" in error


@pytest.mark.parametrize("code", ["result = object()", "result = {(1, 2): 3}", "result = float('nan')", "result = [1]\nresult.append(result)"])
def test_a_result_that_is_not_plain_data_fails_with_a_message(tmp_path, code):
    process, result, error = run(tmp_path, code)
    assert process.returncode == 1 and result is None and error.startswith("result is not plain data")


def test_a_result_over_its_limit_fails_naming_the_limit(tmp_path):
    _, result, error = run(tmp_path, f"result = 'x' * {LIMIT}")
    assert result is None and error == "The Result is over the 256 KB limit."


def test_a_script_that_exits_cleanly_keeps_its_result(tmp_path):
    process, result, _ = run(tmp_path, "import sys\nresult = 2\nsys.exit(0)")
    assert process.returncode == 0 and result == "2"


@pytest.mark.parametrize("written", [b"nonsense", b"[]", b'{"other": 1}', b'{"result": NaN}', b'{"result": "\\ud800"}'])
def test_an_outcome_the_script_forged_or_broke_is_refused(written):
    assert read_outcome(written, LIMIT) == (None, "The Result could not be read.")


async def test_a_run_with_inputs_places_them_apart_from_the_code_and_reads_the_outcome():
    runtime = ScriptedRuntime([exec_output(), exec_output(), exec_output(), exec_output(stdout=b'{"result": 1}')])
    output: ExecOutput = await runtime.run_python("cid", "result = 1", 30, 1, inputs_json='{"a": 1}')
    code, inputs, script, read = runtime.calls
    assert code["stdin"] == b"result = 1" and inputs["stdin"] == b'{"a": 1}'
    assert AUTOMATION_BOOTSTRAP in script["command"] and script["command"][-2] == "/workspace/.run/1.outcome.json"
    assert read["command"][-2] == "/workspace/.run/1.outcome.json" and output.outcome == b'{"result": 1}'


async def test_a_killed_run_is_reported_without_reading_an_outcome():
    runtime = ScriptedRuntime([exec_output(), exec_output(), exec_output(exit_code=137)])
    output = await runtime.run_python("cid", "result = 1", 30, 1, inputs_json="{}")
    assert len(runtime.calls) == 3 and output.exit_code == 137 and output.outcome is None
