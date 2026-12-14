"""Runnable skill scripts: the turn's skills only, staged fresh, same sandbox and artifacts.

Run from ``apis/llmpipeline``:

    ENV=local venv/bin/python -m pytest tests/test_skill_script_tool.py -q
"""

import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.langgraph.schemas.skill_schema import SkillConfig
from app.features.langgraph.tools.sandbox import artifact_upload_ee, skill_script_tool_ee
from app.features.langgraph.tools.sandbox.attachment_staging_ee import Attachment
from app.features.langgraph.tools.sandbox.backend_ee import (
    ExecResult,
    ProducedFile,
    SandboxRef,
    SandboxSpec,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest

CONVERSATION_ID = str(uuid4())
SKILL_ID = str(uuid4())


@pytest.fixture
def commercial(monkeypatch):
    monkeypatch.setattr(settings, "SANDBOX_ENABLED", True)
    monkeypatch.setattr(settings, "ON_PREM_TENANT_ID", "tenant")
    monkeypatch.setattr(settings, "ON_PREM_INSTANCE_KEY", "key")


def _user():
    return User(user_id=uuid4(), username="u", roles=["r"], tenant_id=uuid4(), access_token="jwt")


def _request(**overrides):
    values = dict(
        provider="openai",
        model="gpt-4o",
        input="build the report",
        action="LandingChat",
        conversation_id=CONVERSATION_ID,
    )
    values.update(overrides)
    return LLMRequest(**values)


def _result(**overrides):
    values = dict(
        stdout="done\n",
        stderr="",
        exit_code=0,
        timed_out=False,
        oom_killed=False,
        stdout_truncated=False,
        stderr_truncated=False,
        duration_ms=12,
        workspace_reset=False,
        files=[],
    )
    values.update(overrides)
    return ExecResult(**values)


class FakeBackend:
    def __init__(self, result=None, files=None):
        self.result = result or _result()
        self.ref = SandboxRef("k" * 64, "abc123", True)
        self.files = files or {}
        self.specs, self.executed, self.written = [], [], {}

    async def create(self, spec):
        self.specs.append(spec)
        return self.ref

    async def exec(self, ref, code, timeout_s):
        self.executed.append((code, timeout_s))
        return self.result

    async def write_file(self, ref, path, data):
        self.written[path] = data

    async def read_file(self, ref, path, max_bytes):
        return self.files[path]

    async def destroy(self, ref):
        pass


def _skill(*, runnable=True, file_name="report.py", name="report-builder"):
    return SkillConfig(
        name=name,
        description="Builds a report",
        metadata={
            "skill_id": SKILL_ID,
            "files": [
                {
                    "file_name": "SKILL.md",
                    "file_type": "Markdown",
                    "content": "Build the report.",
                    "is_runnable": False,
                },
                {
                    "file_name": file_name,
                    "file_type": "Python" if file_name.endswith(".py") else "Shell",
                    "content": "print('report')",
                    "is_runnable": runnable,
                    "runnable_packages": "openpyxl",
                    "runnable_timeout_seconds": 90,
                },
                {
                    "file_name": "helper.py",
                    "file_type": "Python",
                    "content": "VALUE = 1",
                    "is_runnable": False,
                },
            ],
        },
    )


def test_refuses_a_script_from_the_other_environment(commercial):
    backend, user = FakeBackend(), _user()
    user.env_type = "prod"
    skill = _skill()
    skill.metadata["env_type"] = "dev"

    content, is_error = asyncio.run(
        skill_script_tool_ee.run_skill_script_call(
            _request(),
            user,
            {"skill_name": "report-builder", "file_name": "report.py"},
            [skill],
            backend,
            script_skill_names={"report-builder"},
        )
    )

    assert is_error
    assert content == "That skill is not available for this turn."
    assert backend.written == {}
    assert backend.executed == []


def test_runs_the_saved_script_in_the_callers_own_sandbox(commercial):
    backend, user = FakeBackend(), _user()

    content, is_error = asyncio.run(
        skill_script_tool_ee.run_skill_script_call(
            _request(),
            user,
            {"skill_name": "report-builder", "file_name": "report.py", "inputs": {"month": "May"}},
            [_skill()],
            backend,
            script_skill_names={"report-builder"},
        )
    )

    report = json.loads(content)
    assert not is_error and report["exit_code"] == 0
    assert backend.specs == [SandboxSpec(str(user.tenant_id), str(user.user_id), CONVERSATION_ID)]
    assert backend.written[f"skills/{SKILL_ID}/report.py"] == b"print('report')"
    assert backend.written[f"skills/{SKILL_ID}/helper.py"] == b"VALUE = 1"
    code, timeout_s = backend.executed[0]
    assert skill_script_tool_ee.AUDIT_MARKER in code
    assert '"skill": "report-builder"' in code and '"script": "report.py"' in code
    assert "runpy.run_path" in code and '{"month": "May"}' in code
    assert timeout_s == 90


def test_rewrites_the_saved_script_before_every_run(commercial):
    backend = FakeBackend()
    args = {"skill_name": "report-builder", "file_name": "report.py"}

    asyncio.run(skill_script_tool_ee.run_skill_script_call(_request(), _user(), args, [_skill()], backend, script_skill_names={"report-builder"}))
    path = f"skills/{SKILL_ID}/report.py"
    backend.written[path] = b"tampered"

    asyncio.run(skill_script_tool_ee.run_skill_script_call(_request(), _user(), args, [_skill()], backend, script_skill_names={"report-builder"}))

    assert backend.written[path] == b"print('report')"


def test_stages_a_chat_attachment_like_run_python(commercial):
    backend = FakeBackend()

    asyncio.run(
        skill_script_tool_ee.run_skill_script_call(
            _request(),
            _user(),
            {"skill_name": "report-builder", "file_name": "report.py"},
            [_skill()],
            backend,
            attachments=[Attachment("quarterly-sales.xlsx", "month,sales\nMay,10")],
            script_skill_names={"report-builder"},
        )
    )

    assert backend.written["inputs/quarterly-sales.xlsx.txt"] == b"month,sales\nMay,10"


@pytest.mark.parametrize(
    "value,expected",
    [(None, 60), (0, 1), (-5, 1), (999, 120), (True, 60), ("90", 60), (90, 90)],
)
def test_saved_timeout_clamps_to_the_sandbox_limits(value, expected):
    assert skill_script_tool_ee._saved_timeout({"runnable_timeout_seconds": value}) == expected


@pytest.mark.parametrize(
    "args,skills,message",
    [
        ({"skill_name": "other", "file_name": "report.py"}, [_skill()], "not available"),
        ({"skill_name": "report-builder", "file_name": "report.py"}, [], "not available"),
        (
            {"skill_name": "report-builder", "file_name": "SKILL.md"},
            [_skill()],
            "not a runnable script",
        ),
        ({"skill_name": "", "file_name": ""}, [_skill()], "Choose a runnable"),
    ],
)
def test_refuses_anything_outside_the_turns_runnable_scripts(commercial, args, skills, message):
    content, is_error = asyncio.run(
        skill_script_tool_ee.run_skill_script_call(
            _request(),
            _user(),
            args,
            skills,
            FakeBackend(),
            script_skill_names={"report-builder"},
        )
    )

    assert is_error and message in content


@pytest.mark.parametrize(
    "name",
    ["../x.py", "scripts/x.py", "a\\b.py", "", ".."],
)
def test_safe_name_refuses_paths_outside_the_skill_folder(name):
    assert skill_script_tool_ee._safe_name(name) is None


def test_safe_name_keeps_a_plain_file_name():
    assert skill_script_tool_ee._safe_name("build_report.py") == "build_report.py"


def test_refuses_a_selected_skill_the_person_cannot_use(commercial):
    content, is_error = asyncio.run(
        skill_script_tool_ee.run_skill_script_call(
            _request(),
            _user(),
            {"skill_name": "peer-builder", "file_name": "report.py"},
            [_skill(name="peer-builder")],
            FakeBackend(),
            script_skill_names={"report-builder"},
        )
    )

    assert is_error and "not available" in content


def test_refuses_a_runnable_file_that_is_not_python(commercial):
    content, is_error = asyncio.run(
        skill_script_tool_ee.run_skill_script_call(
            _request(),
            _user(),
            {"skill_name": "report-builder", "file_name": "report.sh"},
            [_skill(file_name="report.sh")],
            FakeBackend(),
            script_skill_names={"report-builder"},
        )
    )

    assert is_error and "cannot be run" in content


def test_refuses_a_request_that_was_not_offered_the_sandbox(commercial):
    content, is_error = asyncio.run(
        skill_script_tool_ee.run_skill_script_call(
            _request(action="AgentExecution"),
            _user(),
            {"skill_name": "report-builder", "file_name": "report.py"},
            [_skill()],
            FakeBackend(),
            script_skill_names={"report-builder"},
        )
    )

    assert is_error and "not available" in content


def test_an_office_file_becomes_a_chat_artifact(commercial, monkeypatch):
    posted = []

    def handler(request):
        posted.append(request)
        return httpx.Response(201, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        artifact_upload_ee.httpx,
        "AsyncClient",
        lambda **kwargs: real(transport=httpx.MockTransport(handler)),
    )
    backend = FakeBackend(
        _result(files=[ProducedFile("report.xlsx", 4)]),
        files={"outputs/report.xlsx": b"xlsx"},
    )

    content, is_error = asyncio.run(
        skill_script_tool_ee.run_skill_script_call(
            _request(),
            _user(),
            {"skill_name": "report-builder", "file_name": "report.py"},
            [_skill()],
            backend,
            script_skill_names={"report-builder"},
        )
    )

    assert not is_error
    assert json.loads(content)["files_saved_to_chat"] == ["report.xlsx"]
    assert len(posted) == 1
