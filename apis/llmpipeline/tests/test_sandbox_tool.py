"""The chat code sandbox tool: the gate, the session key, the HTTP backend, a run, outputs and large connector results.

Run from ``apis/llmpipeline``:

    ENV=local venv/bin/python -m pytest tests/test_sandbox_tool.py -q
"""

import asyncio
import base64
import json
from uuid import uuid4

import httpx
import pytest

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.services.tool_skill_selector import ToolSkillSelectionResponse
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.sandbox import artifact_upload_ee, sandbox_tool_ee
from app.features.langgraph.tools.sandbox.backend_ee import (
    CodeTooLarge,
    ExecResult,
    FileTooLarge,
    PathNotAllowed,
    ProducedFile,
    SandboxGone,
    SandboxLimitReached,
    SandboxRef,
    SandboxSpec,
    SandboxUnavailable,
)
from app.features.langgraph.tools.sandbox.remote_docker_backend_ee import RemoteDockerBackend
from app.features.langgraph.tools.sandbox.session_key_ee import derive_session_key
from app.features.langgraph.tools.tool_executor import ToolExecutor
from app.features.langgraph.tools.tool_loader import load_platform_tools
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_resolver import resolve_tools
from app.features.llm_providers.llm_providers_schemas import LLMRequest

CONVERSATION_ID = str(uuid4())


@pytest.fixture
def commercial(monkeypatch):
    monkeypatch.setattr(settings, "SANDBOX_ENABLED", True)
    monkeypatch.setattr(settings, "ON_PREM_TENANT_ID", "tenant")
    monkeypatch.setattr(settings, "ON_PREM_INSTANCE_KEY", "key")


def _user():
    return User(user_id=uuid4(), username="u", roles=["r"], tenant_id=uuid4(), access_token="jwt")


def _request(**overrides):
    values = dict(provider="openai", model="gpt-4o", input="hi", action="LandingChat", conversation_id=CONVERSATION_ID)
    values.update(overrides)
    return LLMRequest(**values)


def _result(**overrides):
    values = dict(
        stdout="42\n", stderr="", exit_code=0, timed_out=False, oom_killed=False,
        stdout_truncated=False, stderr_truncated=False, duration_ms=12, workspace_reset=False, files=[],
    )
    values.update(overrides)
    return ExecResult(**values)


class FakeBackend:
    def __init__(self, result=None, error=None, files=None):
        self.result = result or _result()
        self.error = error
        self.files = files or {}
        self.specs, self.executed, self.written = [], [], {}

    async def create(self, spec):
        if self.error:
            raise self.error
        self.specs.append(spec)
        return SandboxRef("k" * 64, "abc123", True)

    async def exec(self, ref, code, timeout_s):
        self.executed.append((code, timeout_s))
        return self.result

    async def write_file(self, ref, path, data):
        self.written[path] = data

    async def read_file(self, ref, path, max_bytes):
        return self.files[path]

    async def destroy(self, ref):
        pass


def test_session_key_is_per_tenant_user_and_conversation():
    tenant, user = uuid4(), uuid4()
    key = derive_session_key(tenant, user, "c1")
    assert key == derive_session_key(str(tenant).upper(), str(user), "c1")
    assert len(key) == 64 and int(key, 16) >= 0
    assert key != derive_session_key(tenant, uuid4(), "c1")
    assert key != derive_session_key(uuid4(), user, "c1")
    assert key != derive_session_key(tenant, user, "c2")


@pytest.mark.parametrize(
    "overrides",
    [
        dict(action="AgentExecution"),
        dict(is_temp_chat=True),
        dict(is_chat_agent=True),
        dict(is_voice_agent=True),
        dict(channel="voice"),
        dict(conversation_id=None),
    ],
)
def test_tool_is_not_offered_outside_plain_home_chat(commercial, overrides):
    assert sandbox_tool_ee.sandbox_offered(_request())
    assert not sandbox_tool_ee.sandbox_offered(_request(**overrides))


def test_tool_is_not_offered_when_switched_off_or_community(commercial, monkeypatch):
    monkeypatch.setattr(settings, "SANDBOX_ENABLED", False)
    assert not sandbox_tool_ee.sandbox_offered(_request())
    monkeypatch.setattr(settings, "SANDBOX_ENABLED", True)
    monkeypatch.setattr(settings, "ON_PREM_TENANT_ID", "")
    assert not sandbox_tool_ee.sandbox_offered(_request())


def test_tool_is_registered_but_only_resolved_when_offered(commercial, monkeypatch):
    registry = ToolRegistry()
    load_platform_tools(registry)
    assert registry.get("run_python") is not None

    offered = asyncio.run(resolve_tools(registry, ["run_python"], _request()))
    voice = asyncio.run(resolve_tools(registry, ["run_python"], _request(is_voice_agent=True, channel="voice")))
    no_request = asyncio.run(resolve_tools(registry, ["run_python"], None))
    assert [tool.name for tool in offered] == ["run_python"]
    assert voice == [] and no_request == []


def test_tool_is_not_registered_when_off_or_community(monkeypatch):
    monkeypatch.setattr(settings, "SANDBOX_ENABLED", False)
    registry = ToolRegistry()
    load_platform_tools(registry)
    assert registry.get("run_python") is None

    monkeypatch.setattr(settings, "SANDBOX_ENABLED", True)
    monkeypatch.setattr(settings, "ON_PREM_TENANT_ID", "")
    monkeypatch.setattr(settings, "ON_PREM_INSTANCE_KEY", "")
    registry = ToolRegistry()
    load_platform_tools(registry)
    assert registry.get("run_python") is None


def _plan(monkeypatch, request, configured):
    seen = {}

    async def fake_selection(**kwargs):
        seen.update(kwargs)
        return ToolSkillSelectionResponse(tool_names=["run_python", "email_send"], skill_names=[])

    monkeypatch.setattr(graph_factory, "select_tools_and_skills", fake_selection)
    user = _user()
    selector = graph_factory._create_agent_selector_node(
        model=None, tool_registry=ToolRegistry(), skill_registry=SkillRegistry(), request=request,
        user=user, explicit_tool_names=configured, explicit_skill_names=None,
    )
    result = asyncio.run(selector({"metadata": {"request": request, "user": user}, "messages": []}))
    return seen, result["metadata"]["selected_tool_names"]


def test_planner_may_pick_the_sandbox_only_for_an_offered_request(commercial, monkeypatch):
    seen, selected = _plan(monkeypatch, _request(), ["email_send"])
    assert seen["allowed_tool_names"] == ["email_send", "run_python"]
    assert selected == ["run_python", "email_send"]

    seen, selected = _plan(monkeypatch, _request(is_temp_chat=True), ["email_send"])
    assert seen["allowed_tool_names"] == ["email_send"]
    assert selected == ["email_send"]


def _transport(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_backend_sends_the_token_and_the_derived_key():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"sandbox_id": "abc", "created": True})

    backend = RemoteDockerBackend("http://sandbox-api:4007/", "secret", _transport(handler))
    spec = SandboxSpec("t1", "u1", "c1")
    ref = asyncio.run(backend.create(spec))
    assert ref.session_key == derive_session_key("t1", "u1", "c1")
    assert seen[0].headers["authorization"] == "Bearer secret"
    assert seen[0].url.path == f"/v1/sessions/{ref.session_key}"
    assert json.loads(seen[0].content)["context"] == {"tenant_id": "t1", "user_id": "u1", "conversation_id": "c1"}


def test_backend_maps_exec_output_and_files():
    payload = {
        "stdout": "hi", "stderr": "", "exit_code": 0, "timed_out": False, "oom_killed": False,
        "stdout_truncated": False, "stderr_truncated": False, "duration_ms": 5, "workspace_reset": False,
        "files": [{"path": "chart.png", "size_bytes": 10}],
    }
    backend = RemoteDockerBackend("http://s", "t", _transport(lambda request: httpx.Response(200, json=payload)))
    result = asyncio.run(backend.exec(SandboxRef("k", "i", True), "print(1)", 30))
    assert result.stdout == "hi" and result.files == [ProducedFile("chart.png", 10)]


@pytest.mark.parametrize(
    "response,error",
    [
        (httpx.Response(429, json={"code": "limit_reached"}), SandboxLimitReached),
        (httpx.Response(503, json={"code": "unavailable"}), SandboxUnavailable),
        (httpx.Response(401, json={"detail": {"code": "unauthorized"}}), SandboxUnavailable),
        (httpx.Response(400, json={"code": "path_not_allowed"}), PathNotAllowed),
        (httpx.Response(413, json={"code": "file_too_large"}), FileTooLarge),
        (httpx.Response(413, json={"code": "code_too_large"}), CodeTooLarge),
        (httpx.Response(404, json={"code": "no_such_sandbox"}), SandboxGone),
        (httpx.Response(502, text="bad gateway"), SandboxUnavailable),
    ],
)
def test_backend_maps_errors(response, error):
    backend = RemoteDockerBackend("http://s", "t", _transport(lambda request: response))
    with pytest.raises(error):
        asyncio.run(backend.read_file(SandboxRef("k", "i", True), "a", 1))


def test_backend_reports_an_unreachable_service():
    def refuse(request):
        raise httpx.ConnectError("refused")

    backend = RemoteDockerBackend("http://s", "t", _transport(refuse))
    with pytest.raises(SandboxUnavailable):
        asyncio.run(backend.destroy(SandboxRef("k", "i", True)))


def test_run_python_runs_in_the_callers_own_sandbox(commercial):
    backend, user = FakeBackend(), _user()
    content, is_error = asyncio.run(
        sandbox_tool_ee.run_python_call(_request(), user, {"code": "print(42)", "timeout_seconds": 500}, backend)
    )
    report = json.loads(content)
    assert not is_error and report["exit_code"] == 0 and report["stdout"] == "42\n"
    assert backend.specs == [SandboxSpec(str(user.tenant_id), str(user.user_id), CONVERSATION_ID)]
    assert backend.executed == [("print(42)", 120)]


def test_run_python_refuses_a_request_that_was_not_offered_it(commercial):
    backend = FakeBackend()
    for request in (_request(is_voice_agent=True, channel="voice"), _request(action="AgentExecution")):
        content, is_error = asyncio.run(sandbox_tool_ee.run_python_call(request, _user(), {"code": "1"}, backend))
        assert is_error and "not available" in content
    assert backend.specs == []


def test_run_python_needs_code(commercial):
    content, is_error = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "  "}, FakeBackend()))
    assert is_error and "No code" in content


@pytest.mark.parametrize(
    "error,message",
    [
        (SandboxLimitReached(), "busy"),
        (SandboxUnavailable(), "not available right now"),
        (CodeTooLarge(), "too large"),
        (SandboxGone(), "Run the code again"),
    ],
)
def test_run_python_tells_the_model_and_lets_it_continue(commercial, error, message):
    content, is_error = asyncio.run(
        sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, FakeBackend(error=error))
    )
    assert is_error and message in content


def test_run_python_explains_a_process_limit_failure(commercial):
    backend = FakeBackend(_result(stderr="BlockingIOError: [Errno 11] Resource temporarily unavailable", exit_code=1))
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend))
    assert "processes or threads" in json.dumps(json.loads(content)["notes"])


def test_artifact_names_lose_control_and_direction_characters():
    assert artifact_upload_ee.artifact_name("a\u202egpj.exe\x00\n.png") == "a_gpj.exe__.png"


def test_run_python_reports_limits_and_truncates_output(commercial):
    backend = FakeBackend(
        _result(stdout="x" * 50_000, exit_code=None, timed_out=True, oom_killed=True, workspace_reset=True)
    )
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend))
    report = json.loads(content)
    assert report["stdout"].endswith("[output truncated]") and len(report["stdout"]) < 17_000
    assert len(report["notes"]) == 3


def _artifact_client(monkeypatch, status=201):
    posted = []

    def handler(request):
        posted.append(request)
        return httpx.Response(status, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        artifact_upload_ee.httpx, "AsyncClient",
        lambda **kwargs: real(transport=httpx.MockTransport(handler)),
    )
    return posted


def test_outputs_become_chat_artifacts_with_the_users_token(commercial, monkeypatch):
    posted = _artifact_client(monkeypatch)
    backend = FakeBackend(
        _result(files=[ProducedFile("chart.png", 3), ProducedFile("report.xlsx", 4)]),
        files={"outputs/chart.png": b"png", "outputs/report.xlsx": b"xlsx"},
    )
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend))
    assert json.loads(content)["files_saved_to_chat"] == ["chart.png", "report.xlsx"]
    assert [item.headers["authorization"] for item in posted] == ["Bearer jwt"] * 2
    first = json.loads(posted[0].content)
    assert first["conversationId"] == CONVERSATION_ID and first["origin"] == "Generated"
    assert first["contentType"] == "image/png" and first["sizeBytes"] == 3
    assert first["blobPath"] == "data:image/png;base64," + base64.b64encode(b"png").decode()
    assert posted[0].url.path.endswith("/assist/chat-artifacts")


def test_oversized_and_disallowed_outputs_are_dropped_and_reported(commercial, monkeypatch):
    posted = _artifact_client(monkeypatch)
    backend = FakeBackend(
        _result(files=[ProducedFile("big.csv", 11 * 1024 * 1024), ProducedFile("tool.exe", 5), ProducedFile("a/b#c.txt", 2)]),
        files={"outputs/a/b#c.txt": b"hi"},
    )
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend))
    report = json.loads(content)
    dropped = {item["name"]: item["reason"] for item in report["files_not_saved"]}
    assert dropped == {"big.csv": "the file is larger than 10 MB", "tool.exe": "this file type cannot be shown in the chat"}
    assert report["files_saved_to_chat"] == ["a_b_c.txt"]
    assert len(posted) == 1


def test_a_rejected_upload_is_reported_not_raised(commercial, monkeypatch):
    _artifact_client(monkeypatch, status=404)
    backend = FakeBackend(_result(files=[ProducedFile("a.txt", 2)]), files={"outputs/a.txt": b"hi"})
    content, is_error = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend))
    assert not is_error and json.loads(content)["files_not_saved"][0]["name"] == "a.txt"


def test_a_large_connector_result_is_saved_as_an_input_file(commercial):
    backend, user = FakeBackend(), _user()
    big = json.dumps({"rows": ["x" * 100] * 400})
    text = asyncio.run(sandbox_tool_ee.save_connector_result(_request(), user, "gmail.search", big, backend))
    path = next(iter(backend.written))
    assert path.startswith("inputs/gmail_search-") and backend.written[path] == big.encode()
    assert f"/workspace/{path}" in text and len(text) < 2_000
    assert backend.specs[0].user_id == str(user.user_id)


def test_small_or_unoffered_connector_results_stay_inline(commercial):
    backend = FakeBackend()
    assert asyncio.run(sandbox_tool_ee.save_connector_result(_request(), _user(), "t", "small", backend)) is None
    big = "x" * 30_000
    assert asyncio.run(sandbox_tool_ee.save_connector_result(_request(is_voice_agent=True, channel="voice"), _user(), "t", big, backend)) is None
    assert backend.written == {}


def test_the_executor_routes_run_python_and_refuses_it_elsewhere(commercial, monkeypatch):
    backend = FakeBackend()
    sandbox_tool_ee.set_backend(backend)
    try:
        executor = ToolExecutor([], _request(), _user())
        message = asyncio.run(executor.try_connector("run_python", {"code": "print(1)"}, tool_call_id="1"))
        assert message.status == "success" and json.loads(message.content)["exit_code"] == 0

        voice = ToolExecutor([], _request(is_voice_agent=True, channel="voice"), _user())
        refused = asyncio.run(voice.try_connector("run_python", {"code": "print(1)"}, tool_call_id="2"))
        assert refused.status == "error" and len(backend.executed) == 1
    finally:
        sandbox_tool_ee.set_backend(None)
