"""The chat code sandbox tool: the gate, the session key, the HTTP backend, a run, outputs and large connector results.

Run from ``apis/llmpipeline``:

    ENV=local venv/bin/python -m pytest tests/test_sandbox_tool.py -q
"""

import asyncio
import base64
import json
import time
from uuid import UUID, uuid4

import httpx
import jwt as pyjwt
import pytest

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.services.tool_skill_selector import ToolSkillSelectionResponse
from app.features.langgraph.nodes.tool_node import create_tool_node
from app.features.langgraph.skills.skill_registry import SkillRegistry
from langchain_core.messages import AIMessage, HumanMessage

from app.features.langgraph.services.tool_approval import build_tool_approval_map
from app.features.langgraph.tools.sandbox import artifact_restore_ee, artifact_upload_ee, attachment_staging_ee, audit_upload_ee, sandbox_tool_ee
from app.features.langgraph.tools.sandbox.backend_ee import (
    CodeTooLarge,
    ExecResult,
    FileTooLarge,
    PathNotAllowed,
    ProducedFile,
    SandboxGone,
    SandboxLimitReached,
    SandboxQuotaReached,
    SandboxRef,
    SandboxSpec,
    SandboxUnavailable,
    SandboxUserBusy,
)
from app.features.langgraph.tools.sandbox.remote_docker_backend_ee import RemoteDockerBackend
from app.features.langgraph.tools.sandbox.session_key_ee import derive_session_key
from app.features.langgraph.tools.sandbox.skill_staging_ee import stage_skill_files
from app.features.langgraph.tools.tool_config_utils import configured_tool_roots, expand_tool_config, platform_candidate_entries
from app.features.langgraph.tools import tool_executor
from app.features.langgraph.tools.tool_executor import ToolExecutor
from app.features.langgraph.tools.tool_loader import load_platform_tools
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_resolver import resolve_tools
from app.features.llm_providers.llm_providers_schemas import LLMRequest

CONVERSATION_ID = str(uuid4())
_REAL_ASYNC_CLIENT = httpx.AsyncClient


@pytest.fixture(autouse=True)
def no_staged_files(monkeypatch):
    attachment_staging_ee._staged.clear()
    sandbox_tool_ee._call_sandboxes.clear()
    artifact_restore_ee._restored.clear()
    artifact_restore_ee._originals.clear()
    _chat_files(monkeypatch, {})


@pytest.fixture(autouse=True)
def fast_audit_retries(monkeypatch):
    audit_upload_ee._pending.clear()
    monkeypatch.setattr(audit_upload_ee, "AUDIT_RETRY_DELAYS_S", (0, 0, 0, 0))


async def _run_and_drain(backend, user=None, code="print(1)"):
    result = await sandbox_tool_ee.run_python_call(_request(), user or _user(), {"code": code}, backend)
    await audit_upload_ee.wait_for_pending_audits()
    return result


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
    def __init__(self, result=None, error=None, files=None, ref=None):
        self.result = result or _result()
        self.error = error
        self.ref = ref or SandboxRef("k" * 64, "abc123", True)
        self.files = files or {}
        self.specs, self.executed, self.written = [], [], {}

    async def create(self, spec):
        if self.error:
            raise self.error
        self.specs.append(spec)
        return self.ref

    async def exec(self, ref, code, timeout_s, keep_variables=None):
        self.executed.append((code, timeout_s))
        return self.result

    async def write_file(self, ref, path, data):
        self.written[path] = data

    async def read_file(self, ref, path, max_bytes):
        return self.files[path]

    async def destroy(self, ref):
        pass


def test_session_key_is_per_tenant_and_user():
    tenant, user = uuid4(), uuid4()
    key = derive_session_key(tenant, user)
    assert key == derive_session_key(str(tenant).upper(), str(user))
    assert len(key) == 64 and int(key, 16) >= 0
    assert key != derive_session_key(tenant, uuid4())
    assert key != derive_session_key(uuid4(), user)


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


def test_home_chat_binds_the_sandbox_without_the_planner_and_temp_chat_does_not(commercial, monkeypatch):
    seen, selected = _plan(monkeypatch, _request(), ["workspace_navigate"])
    assert seen == {}
    assert selected == ["workspace_navigate", "run_python", "save_automation"]

    seen, selected = _plan(monkeypatch, _request(is_temp_chat=True), ["workspace_navigate"])
    assert selected == ["workspace_navigate"]


def test_home_chat_with_a_connector_runs_the_planner(commercial, monkeypatch):
    seen, selected = _plan(monkeypatch, _request(), ["workspace_navigate", "email_send"])

    assert seen["allowed_tool_names"] == ["email_send"]
    assert selected == ["workspace_navigate", "email_send", "run_python", "save_automation"]


def _transport(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_backend_sends_the_token_and_the_derived_key():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"sandbox_id": "abc", "workspace_id": "w1", "created": True})

    backend = RemoteDockerBackend("http://sandbox-api:4007/", "secret", _transport(handler))
    spec = SandboxSpec("t1", "u1", "c1")
    ref = asyncio.run(backend.create(spec))
    assert ref.session_key == derive_session_key("t1", "u1") and ref.workspace_id == "w1"
    assert seen[0].headers["authorization"] == "Bearer secret"
    assert seen[0].url.path == f"/v1/sessions/{ref.session_key}"
    assert json.loads(seen[0].content)["context"] == {"tenant_id": "t1", "user_id": "u1", "conversation_id": "c1"}


def test_one_person_gets_the_same_key_in_every_chat_and_another_person_does_not():
    def handler(request):
        return httpx.Response(200, json={"workspace_id": "w", "created": True})

    backend = RemoteDockerBackend("http://s", "t", _transport(handler))
    first, second, other = (
        asyncio.run(backend.create(SandboxSpec(tenant, user, chat)))
        for tenant, user, chat in (("t1", "u1", "c1"), ("t1", "u1", "c2"), ("t1", "u2", "c1"))
    )
    assert first.session_key == second.session_key != other.session_key


def test_a_sandbox_service_that_sends_no_workspace_is_reported_as_unavailable():
    backend = RemoteDockerBackend("http://s", "t", _transport(lambda request: httpx.Response(200, json={"sandbox_id": "abc", "created": True})))
    with pytest.raises(SandboxUnavailable):
        asyncio.run(backend.create(SandboxSpec("t1", "u1", "c1")))


def test_backend_sends_the_workspace_it_was_given_with_every_call():
    seen = []

    def handler(request):
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={
                "stdout": "", "stderr": "", "exit_code": 0, "timed_out": False, "oom_killed": False,
                "stdout_truncated": False, "stderr_truncated": False, "duration_ms": 1, "workspace_reset": False, "files": [],
            })
        return httpx.Response(200, content=b"x")

    backend = RemoteDockerBackend("http://s", "t", _transport(handler))
    ref = SandboxRef("k" * 64, "w1", True)
    asyncio.run(backend.exec(ref, "1", 5))
    asyncio.run(backend.write_file(ref, "inputs/a", b"x"))
    asyncio.run(backend.read_file(ref, "outputs/a", 10))
    execution, write, read = seen
    assert json.loads(execution.content)["workspace_id"] == "w1"
    assert json.loads(write.content)["workspace_id"] == "w1"
    assert read.url.params["workspace_id"] == "w1"


def test_backend_maps_exec_output_and_files():
    payload = {
        "stdout": "hi", "stderr": "", "exit_code": 0, "timed_out": False, "oom_killed": False,
        "stdout_truncated": False, "stderr_truncated": False, "duration_ms": 5, "workspace_reset": False,
        "files": [{"path": "chart.png", "size_bytes": 10}],
        "audit_entry": {"outcome": "success", "code": "print(1)"},
    }
    backend = RemoteDockerBackend("http://s", "t", _transport(lambda request: httpx.Response(200, json=payload)))
    result = asyncio.run(backend.exec(SandboxRef("k", "i", True), "print(1)", 30))
    assert result.stdout == "hi" and result.files == [ProducedFile("chart.png", 10)]
    assert result.audit_entry == {"outcome": "success", "code": "print(1)"}


@pytest.mark.parametrize(
    "response,error",
    [
        (httpx.Response(429, json={"code": "limit_reached"}), SandboxLimitReached),
        (httpx.Response(429, json={"code": "user_busy"}), SandboxUserBusy),
        (httpx.Response(429, json={"code": "runs_per_minute"}), SandboxQuotaReached),
        (httpx.Response(429, json={"code": "workspace_runs"}), SandboxQuotaReached),
        (httpx.Response(429, json={"code": "workspace_daily_seconds"}), SandboxQuotaReached),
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
        (SandboxLimitReached(), "sandbox on this server is busy"),
        (SandboxQuotaReached("Limit reached: each person can run code 10 times a minute."), "10 times a minute"),
        (SandboxUserBusy(), "running other code for this user"),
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


def test_run_python_posts_the_audit_entry_with_the_users_token(commercial, monkeypatch):
    posted = []

    def handler(request):
        if request.url.path.endswith("/code-audit/entries"):
            posted.append(request)
            return httpx.Response(201, json={"data": None})
        return httpx.Response(404, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        audit_upload_ee.httpx, "AsyncClient",
        lambda **kwargs: real(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "k" * 64)
    monkeypatch.setattr(settings, "APP_BASE_URL", "example.test")
    entry = {"conversation_id": CONVERSATION_ID, "code": "print(1)", "outcome": "success", "files": ["a.csv"]}
    backend = FakeBackend(_result(audit_entry=entry))
    user = _user()
    asyncio.run(_run_and_drain(backend, user))
    assert len(posted) == 1
    assert posted[0].headers["authorization"] == "Bearer jwt"
    claims = pyjwt.decode(
        posted[0].headers["x-code-audit-token"],
        "k" * 64,
        algorithms=["HS512"],
        audience="https://example.test/code-audit",
        issuer="https://example.test",
    )
    assert claims["uid"] == str(user.user_id) and claims["tid"] == str(user.tenant_id)
    assert claims["exp"] - claims["iat"] == audit_upload_ee.AUDIT_TOKEN_LIFETIME_S
    assert posted[0].url.path.endswith("/code-audit/entries")
    body = json.loads(posted[0].content)
    assert UUID(body.pop("entry_id")).version == 4
    assert body == entry


def test_a_failed_audit_post_does_not_fail_the_run(commercial, monkeypatch):
    def handler(request):
        return httpx.Response(500, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        audit_upload_ee.httpx, "AsyncClient",
        lambda **kwargs: real(transport=httpx.MockTransport(handler)),
    )
    warnings = []
    monkeypatch.setattr(audit_upload_ee.logger, "warning", lambda message, *args: warnings.append(message % args))
    backend = FakeBackend(_result(audit_entry={"outcome": "success", "code": "print(1)"}))
    content, is_error = asyncio.run(_run_and_drain(backend))
    assert not is_error and json.loads(content)["exit_code"] == 0
    lost = [line for line in warnings if line.startswith("sandbox audit upload")]
    assert len(lost) == 1 and "sandbox_audit_entry_lost reason=rejected_500_after_4_attempts" in lost[0]
    assert '"code": "print(1)"' in lost[0]


def test_an_audit_post_exception_does_not_fail_the_run(commercial, monkeypatch):
    def handler(request):
        if request.url.path.endswith("/code-audit/entries"):
            raise RuntimeError("boom")
        return httpx.Response(404, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        audit_upload_ee.httpx, "AsyncClient",
        lambda **kwargs: real(transport=httpx.MockTransport(handler)),
    )
    backend = FakeBackend(_result(audit_entry={"outcome": "success"}))
    content, is_error = asyncio.run(_run_and_drain(backend))
    assert not is_error and json.loads(content)["exit_code"] == 0


def test_a_failed_sandbox_run_posts_the_entry_carried_by_the_error(commercial, monkeypatch):
    posted = []

    def handler(request):
        if request.url.path.endswith("/code-audit/entries"):
            posted.append(request)
            return httpx.Response(201, json={"data": None})
        return httpx.Response(404, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        audit_upload_ee.httpx, "AsyncClient",
        lambda **kwargs: real(transport=httpx.MockTransport(handler)),
    )
    entry = {"outcome": "error", "error": "unavailable"}

    class FailingBackend(FakeBackend):
        async def exec(self, ref, code, timeout_s, keep_variables=None):
            error = SandboxUnavailable("down")
            error.audit_entry = entry
            raise error

    content, is_error = asyncio.run(_run_and_drain(FailingBackend(), code="1"))
    assert is_error and "not available" in content
    assert len(posted) == 1
    body = json.loads(posted[0].content)
    body.pop("entry_id")
    assert body == entry


def _audit_client(monkeypatch, responses):
    calls = []

    def handler(request):
        calls.append(request)
        index = min(len(calls), len(responses)) - 1
        outcome = responses[index]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    real = httpx.AsyncClient
    monkeypatch.setattr(
        audit_upload_ee.httpx, "AsyncClient",
        lambda **kwargs: real(transport=httpx.MockTransport(handler)),
    )
    return calls


def _lost_warnings(monkeypatch):
    warnings = []
    monkeypatch.setattr(audit_upload_ee.logger, "warning", lambda message, *args: warnings.append(message % args))
    return warnings


def _queue_one(user=None):
    async def go():
        audit_upload_ee.queue_run_audit({"outcome": "success", "code": "1"}, user=user or _user())
        await audit_upload_ee.wait_for_pending_audits()

    asyncio.run(go())


def test_the_run_does_not_wait_for_the_audit_upload(commercial, monkeypatch):
    started = []

    async def scenario():
        gate = asyncio.Event()
        real = httpx.AsyncClient

        async def slow(request):
            if not request.url.path.endswith("/code-audit/entries"):
                return httpx.Response(200, json={"data": []})
            started.append(request)
            await gate.wait()
            return httpx.Response(201, json={})

        monkeypatch.setattr(
            audit_upload_ee.httpx, "AsyncClient",
            lambda **kwargs: real(transport=httpx.MockTransport(slow)),
        )
        backend = FakeBackend(_result(audit_entry={"outcome": "success"}))
        content, is_error = await sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend)
        assert not is_error and len(audit_upload_ee._pending) == 1
        gate.set()
        await audit_upload_ee.wait_for_pending_audits()

    asyncio.run(scenario())
    assert len(started) == 1 and not audit_upload_ee._pending


def test_a_failed_audit_upload_is_retried_with_the_same_entry_id_and_a_fresh_token(monkeypatch):
    calls = _audit_client(monkeypatch, [httpx.Response(503), httpx.ConnectError("down"), httpx.Response(201, json={})])
    tokens = iter(["t1", "t2", "t3"])
    monkeypatch.setattr(audit_upload_ee, "issue_audit_token", lambda user: next(tokens))
    warnings = _lost_warnings(monkeypatch)
    _queue_one()
    assert len(calls) == 3 and not warnings
    assert len({json.loads(c.content)["entry_id"] for c in calls}) == 1
    assert [c.headers["x-code-audit-token"] for c in calls] == ["t1", "t2", "t3"]


def test_an_entry_that_keeps_failing_is_dropped_once_with_a_countable_marker(monkeypatch):
    calls = _audit_client(monkeypatch, [httpx.Response(502)])
    warnings = _lost_warnings(monkeypatch)
    _queue_one()
    assert len(calls) == len(audit_upload_ee.AUDIT_RETRY_DELAYS_S)
    assert len(warnings) == 1 and "sandbox_audit_entry_lost reason=rejected_502_after_4_attempts" in warnings[0]


@pytest.mark.parametrize("status", [400, 401, 403, 429])
def test_a_refusal_that_will_not_change_is_dropped_without_retry(monkeypatch, status):
    calls = _audit_client(monkeypatch, [httpx.Response(status)])
    warnings = _lost_warnings(monkeypatch)
    _queue_one()
    assert len(calls) == 1
    assert len(warnings) == 1 and f"reason=rejected_{status}_after_1_attempts" in warnings[0]


def test_a_rate_limited_upload_is_retried_when_the_api_says_when(monkeypatch):
    calls = _audit_client(monkeypatch, [httpx.Response(429, headers={"Retry-After": "60"}), httpx.Response(201, json={})])
    warnings = _lost_warnings(monkeypatch)
    _queue_one()
    assert len(calls) == 2 and not warnings


def test_a_full_queue_drops_the_entry_with_the_marker(monkeypatch):
    calls = _audit_client(monkeypatch, [httpx.Response(201, json={})])
    warnings = _lost_warnings(monkeypatch)
    monkeypatch.setattr(audit_upload_ee, "MAX_QUEUED_AUDITS", 2)

    async def go():
        for _ in range(3):
            audit_upload_ee.queue_run_audit({"outcome": "success"}, user=_user())
        await audit_upload_ee.wait_for_pending_audits()

    asyncio.run(go())
    assert len(calls) == 2
    assert len(warnings) == 1 and "reason=queue_full" in warnings[0]


def test_an_empty_audit_entry_is_not_queued():
    async def go():
        audit_upload_ee.queue_run_audit(None, user=_user())
        assert not audit_upload_ee._pending

    asyncio.run(go())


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
        if request.method == "GET":
            return httpx.Response(404, json={})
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


def test_backend_reads_why_the_previous_sandbox_went_away_and_the_output_limit():
    def handler(request):
        if request.method == "PUT":
            return httpx.Response(200, json={"workspace_id": "w1", "created": True, "previous_end": "reaped"})
        return httpx.Response(200, json={
            "stdout": "", "stderr": "", "exit_code": None, "timed_out": False, "oom_killed": False,
            "stdout_truncated": True, "stderr_truncated": False, "duration_ms": 5, "workspace_reset": False,
            "files": [], "output_limit_hit": True,
        })

    backend = RemoteDockerBackend("http://s", "t", _transport(handler))
    ref = asyncio.run(backend.create(SandboxSpec("t1", "u1", "c1")))
    assert ref.previous_end == "reaped"
    assert asyncio.run(backend.exec(ref, "1", 5)).output_limit_hit


@pytest.mark.parametrize("previous_end,wording", [("switched", "used the sandbox in another of their chats"), ("reaped", "period of time"), ("lost", "stopped working")])
def test_run_python_says_when_it_starts_in_a_new_workspace(commercial, previous_end, wording):
    backend = FakeBackend(ref=SandboxRef("k" * 64, "abc123", True, previous_end))
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend))
    note = json.loads(content)["notes"][0]
    assert wording in note and note.endswith("working files from earlier runs are gone.")


def test_run_python_points_to_the_restored_files_when_it_starts_in_a_new_workspace(commercial, monkeypatch):
    _chat_files(monkeypatch, [_stored("a.csv")])
    backend = FakeBackend(ref=SandboxRef("k" * 64, "abc123", True, "reaped"))
    note = _run(backend)["notes"][0]
    assert "gone except the chat files restored below" in note


def test_run_python_stays_quiet_when_the_sandbox_replaced_nothing(commercial):
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, FakeBackend()))
    assert "notes" not in json.loads(content)


def test_a_connector_result_saved_first_does_not_hide_the_replacement_note(commercial):
    user = _user()
    backend = FakeBackend(ref=SandboxRef("k" * 64, "abc123", False, "reaped"))
    big = json.dumps({"rows": ["x" * 100] * 400})
    asyncio.run(sandbox_tool_ee.save_connector_result(_request(), user, "gmail.search", big, backend))
    attachments = [attachment_staging_ee.Attachment("sales.csv", "a,b")]
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), user, {"code": "1"}, backend, attachments=attachments))
    assert "period of time" in json.loads(content)["notes"][0]
    assert backend.written["inputs/sales.csv"] == b"a,b"


def test_run_python_tells_the_model_its_run_was_stopped_at_the_output_limit(commercial):
    backend = FakeBackend(_result(exit_code=None, stdout_truncated=True, output_limit_hit=True))
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend))
    assert "printed more than the output limit" in json.dumps(json.loads(content)["notes"])


def _attached(name, body):
    return f'<attachment name="{name}">\n{body}\n</attachment>'


def test_attachments_are_read_from_user_messages_only(commercial):
    messages = [
        HumanMessage(content=f"look\n{_attached('sales.csv', 'a,b\n1,2')}"),
        AIMessage(content=_attached("fake.csv", "not the user's")),
        HumanMessage(content=[{"type": "text", "text": _attached("Q&amp;A &quot;x&quot;.json", "{}")}, {"type": "image_url"}]),
    ]
    found = attachment_staging_ee.attachments_in(messages)
    assert [(item.name, item.text) for item in found] == [("sales.csv", "a,b\n1,2"), ('Q&A "x".json', "{}")]


def test_run_python_copies_the_users_attachments_into_inputs_before_running(commercial):
    backend = FakeBackend()
    attachments = [attachment_staging_ee.Attachment("sales.csv", "a,b\n1,2")]
    asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=attachments))
    assert backend.written == {"inputs/sales.csv": b"a,b\n1,2"}


def test_attachments_are_not_copied_again_into_the_same_sandbox_but_are_into_a_new_one(commercial):
    attachments = [attachment_staging_ee.Attachment("sales.csv", "a,b")]
    same = FakeBackend(ref=SandboxRef("k" * 64, "abc123", False))
    writes = []
    same.write_file = lambda ref, path, data: writes.append(path) or asyncio.sleep(0)
    run = lambda backend: asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=attachments))
    run(same)
    run(same)
    assert writes == ["inputs/sales.csv"]
    fresh = FakeBackend(ref=SandboxRef("k" * 64, "def456", True))
    run(fresh)
    assert fresh.written == {"inputs/sales.csv": b"a,b"}


def test_staged_names_are_safe_unique_and_say_when_a_file_is_extracted_text(commercial):
    backend = FakeBackend()
    attachments = [
        attachment_staging_ee.Attachment("../../etc/passwd", "x"),
        attachment_staging_ee.Attachment("report.xlsx", "Sheet: One\na,b"),
        attachment_staging_ee.Attachment("data.csv", "1"),
        attachment_staging_ee.Attachment("data.csv", "2"),
        attachment_staging_ee.Attachment("data.csv", "2"),
        attachment_staging_ee.Attachment("...", "y"),
    ]
    asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=attachments))
    names = sorted(path.removeprefix("inputs/") for path in backend.written)
    assert "passwd" in names and "report.xlsx.txt" in names and "attachment" in names and "data.csv" in names
    assert len([name for name in names if name.startswith("data")]) == 2
    assert all("/" not in name and not name.startswith(".") for name in names)
    assert backend.written["inputs/data.csv"] == b"2"
    assert b"1" in backend.written.values()


def test_only_the_latest_attachments_are_copied(commercial):
    backend = FakeBackend()
    attachments = [attachment_staging_ee.Attachment(f"f{index}.txt", str(index)) for index in range(30)]
    asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=attachments))
    assert len(backend.written) == attachment_staging_ee.MAX_STAGED_FILES and "inputs/f29.txt" in backend.written
    assert "inputs/f0.txt" not in backend.written


def test_a_failed_copy_never_stops_the_run(commercial):
    backend = FakeBackend()

    async def refuse(ref, path, data):
        raise FileTooLarge()

    backend.write_file = refuse
    attachments = [attachment_staging_ee.Attachment("a.txt", "1"), attachment_staging_ee.Attachment("b.txt", "2")]
    content, is_error = asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=attachments))
    assert not is_error and backend.executed


def test_the_executor_copies_attachments_from_the_conversation(commercial):
    backend = FakeBackend()
    sandbox_tool_ee.set_backend(backend)
    try:
        messages = [HumanMessage(content=_attached("sales.csv", "a,b")), AIMessage(content="ok"), HumanMessage(content="chart it")]
        executor = ToolExecutor([], _request(), _user(), messages)
        asyncio.run(executor.try_connector("run_python", {"code": "print(1)"}, tool_call_id="1"))
        assert backend.written == {"inputs/sales.csv": b"a,b"}
    finally:
        sandbox_tool_ee.set_backend(None)


def test_a_new_workspace_gets_the_attachments_again_even_when_the_create_was_not_the_first(commercial):
    attachments = [attachment_staging_ee.Attachment("sales.csv", "a,b")]
    run = lambda backend: asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=attachments))
    old = FakeBackend(ref=SandboxRef("k" * 64, "workspace-one", True))
    run(old)
    assert old.written == {"inputs/sales.csv": b"a,b"}
    new = FakeBackend(ref=SandboxRef("k" * 64, "workspace-two", False))
    run(new)
    assert new.written == {"inputs/sales.csv": b"a,b"}


def test_the_newest_attachment_keeps_the_plain_name(commercial):
    backend = FakeBackend()
    attachments = [attachment_staging_ee.Attachment("data.csv", "old"), attachment_staging_ee.Attachment("data.csv", "new")]
    asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=attachments))
    assert backend.written["inputs/data.csv"] == b"new"
    assert sorted(backend.written.values()) == [b"new", b"old"]


@pytest.mark.parametrize("name", ["\u6587" * 100 + ".csv", "a" * 300 + ".csv", "x." + "b" * 200, "\U0001f600" * 80])
def test_staged_names_stay_short_in_bytes(commercial, name):
    backend = FakeBackend()
    asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=[attachment_staging_ee.Attachment(name, "1")]))
    (path,) = backend.written
    assert 0 < len(path.removeprefix("inputs/").encode()) <= 110


def test_unclosed_attachment_openers_are_read_in_linear_time():
    opener = '<attachment name="a">\n'
    text = opener * 10_000 + "body\n</attachment>" + opener * 10_000
    started = time.monotonic()
    found = attachment_staging_ee.attachments_in([HumanMessage(content=text)])
    assert time.monotonic() - started < 1
    assert len(found) == 1 and len(found[0].text) > 200_000
    started = time.monotonic()
    assert attachment_staging_ee.attachments_in([HumanMessage(content=opener * 20_000)]) == []
    assert time.monotonic() - started < 1


class RecordingBackend(FakeBackend):
    def __init__(self):
        super().__init__()
        self.writes = []

    async def write_file(self, ref, path, data):
        self.writes.append((path, data))
        await super().write_file(ref, path, data)


def _stage(backend, workspace_id, *attachments):
    ref = SandboxRef("k" * 64, workspace_id, False)
    asyncio.run(attachment_staging_ee.stage_attachments(backend, ref, attachments))


def test_a_changed_attachment_with_the_same_name_is_copied_again():
    backend = RecordingBackend()
    _stage(backend, "s1", attachment_staging_ee.Attachment("sales.csv", "a"))
    _stage(backend, "s1", attachment_staging_ee.Attachment("sales.csv", "a"))
    assert len(backend.writes) == 1
    _stage(backend, "s1", attachment_staging_ee.Attachment("sales.csv", "b"))
    assert backend.written["inputs/sales.csv"] == b"b" and len(backend.writes) == 2


def test_the_same_text_under_another_name_is_copied():
    backend = RecordingBackend()
    _stage(backend, "s1", attachment_staging_ee.Attachment("a.csv", "x"))
    _stage(backend, "s1", attachment_staging_ee.Attachment("b.csv", "x"))
    assert sorted(backend.written) == ["inputs/a.csv", "inputs/b.csv"]


def test_the_cache_forgets_the_sandbox_used_least_recently(monkeypatch):
    monkeypatch.setattr(attachment_staging_ee, "REMEMBERED_SESSIONS", 2)
    backend = RecordingBackend()
    attachment = attachment_staging_ee.Attachment("a.csv", "x")
    _stage(backend, "s1", attachment)
    _stage(backend, "s2", attachment)
    _stage(backend, "s1", attachment)
    _stage(backend, "s3", attachment)
    assert len(backend.writes) == 3
    _stage(backend, "s1", attachment)
    assert len(backend.writes) == 3, "the sandbox used most recently is still remembered"
    _stage(backend, "s2", attachment)
    assert len(backend.writes) == 4, "the sandbox used least recently was forgotten"


def test_the_tool_node_hands_the_conversation_to_the_executor(commercial):
    backend = FakeBackend()
    sandbox_tool_ee.set_backend(backend)
    try:
        call = {"name": "run_python", "args": {"code": "print(1)"}, "id": "call-1", "type": "tool_call"}
        request = _request()
        state = {
            "messages": [HumanMessage(content=_attached("sales.csv", "a,b")), AIMessage(content="", tool_calls=[call])],
            "metadata": {"request": request, "user": _user()},
        }
        asyncio.run(create_tool_node([], request)(state))
        assert backend.written == {"inputs/sales.csv": b"a,b"}
    finally:
        sandbox_tool_ee.set_backend(None)


def _stored(name, *, version=1, size=3, origin="Generated", created="2026-01-01T00:00:00Z", data=b"abc", artifact_id=None):
    artifact_id = artifact_id or str(uuid4())
    body = f"data:text/plain;base64,{base64.b64encode(data).decode()}"
    return dict(id=artifact_id, name=name, versionNumber=version, sizeBytes=size, origin=origin, createdOn=created, blobPath=body)


def _chat_files(monkeypatch, stored, list_status=200, fail=False, inline_in_list=False):
    requests = []

    def handler(request):
        requests.append(request)
        if fail:
            raise httpx.ConnectError("refused")
        path = request.url.path
        if "/list/" in path:
            if list_status != 200:
                return httpx.Response(list_status, json={})
            return httpx.Response(200, json={"data": [item if inline_in_list else {**item, "blobPath": "blob"} for item in stored]})
        item = next((i for i in stored if path.endswith(i["id"])), None)
        return httpx.Response(200 if item else 404, json={"data": item})

    chat_files = httpx.MockTransport(handler)
    monkeypatch.setattr(
        httpx, "AsyncClient",
        lambda **kwargs: _REAL_ASYNC_CLIENT(**kwargs) if "transport" in kwargs else _REAL_ASYNC_CLIENT(transport=chat_files),
    )
    return requests


def _run(backend, user=None):
    content, _ = asyncio.run(sandbox_tool_ee.run_python_call(_request(), user or _user(), {"code": "1"}, backend))
    return json.loads(content)


def test_chat_files_are_restored_latest_version_only_under_their_own_names(commercial, monkeypatch):
    requests = _chat_files(monkeypatch, [
        _stored("chart.png", version=1, data=b"old"),
        _stored("chart.png", version=2, size=3, data=b"new"),
        _stored("sheet.csv", data=b"a,b"),
        _stored("photo.png", origin="Uploaded"),
    ])
    backend = FakeBackend()
    report = _run(backend)
    assert backend.written == {"outputs/chart.png": b"new", "outputs/sheet.csv": b"a,b", "inputs/photo.png": b"abc"}
    assert any("restored" in note and "chart.png" in note and "sheet.csv" in note for note in report["notes"])
    assert any("placed in /workspace/inputs/" in note and "photo.png" in note for note in report["notes"])
    assert all(request.headers["authorization"] == "Bearer jwt" for request in requests)
    assert all(CONVERSATION_ID in str(request.url) or "/list/" not in str(request.url) for request in requests)


def test_the_chat_file_list_is_read_without_the_file_contents(commercial, monkeypatch):
    requests = _chat_files(monkeypatch, [_stored("a.csv", origin="Uploaded")])
    _run(FakeBackend())
    listing = next(request for request in requests if "/list/" in str(request.url))
    assert listing.url.params["withContent"] == "false"


def test_a_workspace_is_restored_once_and_a_new_one_again(commercial, monkeypatch):
    requests = _chat_files(monkeypatch, [_stored("a.csv")])
    backend = FakeBackend()
    _run(backend)
    calls = len(requests)
    backend.written.clear()
    _run(backend)
    assert len(requests) == calls + 1, "only the chat's file list is read again"
    assert backend.written == {}
    backend.ref = SandboxRef("k" * 64, "other-workspace", True)
    backend.written.clear()
    _run(backend)
    assert backend.written == {"outputs/a.csv": b"abc"}


def _run_with(backend, *attachments):
    content, _ = asyncio.run(
        sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, attachments=list(attachments))
    )
    return json.loads(content)


def test_an_attached_original_replaces_its_text_copy(commercial, monkeypatch):
    _chat_files(monkeypatch, [_stored("report.xlsx", origin="Uploaded", data=b"PK-real")])
    backend = FakeBackend()
    report = _run_with(backend, attachment_staging_ee.Attachment("report.xlsx", "a,b"))
    assert backend.written == {"inputs/report.xlsx": b"PK-real"}
    assert not any("text copy" in note for note in report.get("notes", []))


def test_an_attachment_without_a_saved_original_keeps_its_text_copy_and_the_run_says_so(commercial, monkeypatch):
    _chat_files(monkeypatch, [])
    backend = FakeBackend()
    report = _run_with(backend, attachment_staging_ee.Attachment("report.xlsx", "a,b"))
    assert backend.written == {"inputs/report.xlsx.txt": b"a,b"}
    assert any("only a text copy" in note and "report.xlsx.txt" in note for note in report["notes"])


def test_an_original_that_cannot_be_read_falls_back_to_the_text_copy(commercial, monkeypatch):
    broken = {**_stored("report.xlsx", origin="Uploaded"), "blobPath": "blob"}
    requests = _chat_files(monkeypatch, [broken])
    original = artifact_restore_ee._download

    async def unreadable(*_):
        return None

    monkeypatch.setattr(artifact_restore_ee, "_download", unreadable)
    backend = FakeBackend()
    report = _run_with(backend, attachment_staging_ee.Attachment("report.xlsx", "a,b"))
    assert backend.written == {"inputs/report.xlsx.txt": b"a,b"}
    assert any("report.xlsx (the file could not be read from the chat)" in note for note in report["notes"])
    assert original and requests


def test_a_file_attached_after_the_sandbox_started_is_placed_on_the_next_run(commercial, monkeypatch):
    stored = [_stored("a.csv", origin="Uploaded", data=b"1")]
    _chat_files(monkeypatch, stored)
    backend = FakeBackend()
    _run(backend)
    backend.written.clear()
    stored.append(_stored("scan.pdf", origin="Uploaded", data=b"%PDF"))
    report = _run(backend)
    assert backend.written == {"inputs/scan.pdf": b"%PDF"}, "the file already placed is not copied again"
    assert any("scan.pdf" in note for note in report["notes"])


def test_a_new_version_of_an_uploaded_file_is_placed_again(commercial, monkeypatch):
    stored = [_stored("a.csv", origin="Uploaded", data=b"1")]
    _chat_files(monkeypatch, stored)
    backend = FakeBackend()
    _run(backend)
    stored.append(_stored("a.csv", origin="Uploaded", version=2, data=b"2"))
    _run(backend)
    assert backend.written["inputs/a.csv"] == b"2"


def test_a_chat_with_no_files_stays_quiet(commercial, monkeypatch):
    _chat_files(monkeypatch, [], list_status=404)
    report = _run(FakeBackend())
    assert "notes" not in report


def test_files_over_the_limits_are_skipped_and_named_and_the_run_still_happens(commercial, monkeypatch):
    big = 10 * 1024 * 1024 + 1
    stored = [_stored("huge.csv", size=big, created="2026-01-30T00:00:00Z")]
    stored += [_stored(f"f{n:02}.txt", created=f"2026-01-{n + 1:02}T00:00:00Z") for n in range(21)]
    _chat_files(monkeypatch, stored)
    backend = FakeBackend()
    report = _run(backend)
    assert backend.executed and report["exit_code"] == 0
    assert len(backend.written) == 20
    skipped = next(note for note in report["notes"] if "not restored" in note)
    assert "huge.csv (the file is larger than 10 MB)" in skipped and "f00.txt" in skipped


def test_the_total_restored_size_is_capped(commercial, monkeypatch):
    each = 9 * 1024 * 1024
    _chat_files(monkeypatch, [
        _stored(f"f{n:02}.txt", size=each, created=f"2026-01-{n + 1:02}T00:00:00Z", data=b"x" * 4) for n in range(13)
    ])
    backend = FakeBackend()
    report = _run(backend)
    assert len(backend.written) == 11
    assert "100 MB" in next(note for note in report["notes"] if "not restored" in note)


@pytest.mark.parametrize("name,written", [
    ("../../etc/passwd", "outputs/.._.._etc_passwd"),
    ("a/b.csv", "outputs/a_b.csv"),
    ("x\u202egpj.exe", "outputs/x_gpj.exe"),
])
def test_names_from_storage_cannot_leave_the_outputs_folder(commercial, monkeypatch, name, written):
    _chat_files(monkeypatch, [_stored(name)])
    backend = FakeBackend()
    _run(backend)
    assert list(backend.written) == [written]


@pytest.mark.parametrize("name", ["..", ".", "é" * 130])
def test_a_name_that_cannot_be_made_safe_is_skipped(commercial, monkeypatch, name):
    _chat_files(monkeypatch, [_stored(name)])
    backend = FakeBackend()
    report = _run(backend)
    assert backend.written == {}
    assert any("not restored" in note for note in report["notes"])


def test_an_unreachable_workspace_api_still_runs_and_says_files_could_not_be_restored(commercial, monkeypatch):
    _chat_files(monkeypatch, [], fail=True)
    backend = FakeBackend()
    report = _run(backend)
    assert backend.executed and report["exit_code"] == 0
    assert any("could not be restored" in note for note in report["notes"])


def test_a_restore_that_timed_out_is_not_tried_again_in_the_same_workspace(commercial, monkeypatch):
    requests = _chat_files(monkeypatch, [_stored("a.csv")])
    monkeypatch.setattr(artifact_restore_ee, "RESTORE_DEADLINE_S", 0.05)

    class Slow(FakeBackend):
        async def write_file(self, ref, path, data):
            await asyncio.sleep(1)

    backend = Slow()
    _run(backend)
    calls = len(requests)
    report = _run(backend)
    assert len(requests) == calls + 1 and "notes" not in report


def test_a_file_already_in_the_list_is_not_downloaded_again(commercial, monkeypatch):
    requests = _chat_files(monkeypatch, [_stored("a.csv")], inline_in_list=True)
    backend = FakeBackend()
    _run(backend)
    assert backend.written == {"outputs/a.csv": b"abc"}
    assert all("/list/" in request.url.path for request in requests)


def test_a_failed_restore_is_tried_again_on_the_next_run(commercial, monkeypatch):
    _chat_files(monkeypatch, [], fail=True)
    backend = FakeBackend()
    _run(backend)
    _chat_files(monkeypatch, [_stored("a.csv")])
    _run(backend)
    assert backend.written == {"outputs/a.csv": b"abc"}


def test_a_sandbox_that_refuses_the_files_still_runs(commercial, monkeypatch):
    _chat_files(monkeypatch, [_stored("a.csv")])

    class Refusing(FakeBackend):
        async def write_file(self, ref, path, data):
            raise SandboxUnavailable("down")

    backend = Refusing()
    report = _run(backend)
    assert backend.executed
    assert any("could not be restored" in note for note in report["notes"])


def test_an_unreadable_file_is_skipped_and_named(commercial, monkeypatch):
    broken = _stored("bad.csv")
    _chat_files(monkeypatch, [broken, _stored("ok.csv")])
    original = artifact_restore_ee._download

    async def download(client, user, artifact_id):
        return None if str(artifact_id) == broken["id"] else await original(client, user, artifact_id)

    monkeypatch.setattr(artifact_restore_ee, "_download", download)
    backend = FakeBackend()
    report = _run(backend)
    assert list(backend.written) == ["outputs/ok.csv"]
    assert any("bad.csv" in note for note in report["notes"])


def test_a_skill_script_run_restores_too(commercial, monkeypatch):
    _chat_files(monkeypatch, [_stored("a.csv")])
    backend = FakeBackend()
    asyncio.run(sandbox_tool_ee.run_python_call(_request(), _user(), {"code": "1"}, backend, files={"skills/x/run.py": b"1"}))
    assert "outputs/a.csv" in backend.written and "skills/x/run.py" in backend.written


def test_a_restore_needs_a_real_conversation_id(commercial, monkeypatch):
    requests = _chat_files(monkeypatch, [_stored("a.csv")])
    backend = FakeBackend()
    content, _ = asyncio.run(
        sandbox_tool_ee.run_python_call(_request(conversation_id="not-a-guid"), _user(), {"code": "1"}, backend)
    )
    assert requests == [] and backend.written == {}


@pytest.mark.parametrize("status", [403, 404])
def test_another_persons_conversation_id_restores_nothing(commercial, monkeypatch, status):
    _chat_files(monkeypatch, [_stored("secret.csv")], list_status=status)
    backend = FakeBackend()
    _run(backend)
    assert backend.written == {}


def test_a_restore_that_takes_too_long_is_cut_off_and_the_run_still_happens(commercial, monkeypatch):
    _chat_files(monkeypatch, [_stored("a.csv")])
    monkeypatch.setattr(artifact_restore_ee, "RESTORE_DEADLINE_S", 0.05)

    class Slow(FakeBackend):
        async def write_file(self, ref, path, data):
            await asyncio.sleep(1)

    backend = Slow()
    report = _run(backend)
    assert backend.executed
    assert any("could not be restored" in note for note in report["notes"])


@pytest.mark.parametrize("refusal", [SandboxLimitReached(), SandboxQuotaReached("Limit reached: try again later.")])
def test_a_refused_skill_unpack_is_not_swallowed(refusal):
    class Refuses(FakeBackend):
        async def exec(self, ref, code, timeout_s, keep_variables=None):
            raise refusal

    ref = SandboxRef("k" * 64, uuid4().hex, True)
    with pytest.raises(type(refusal)):
        asyncio.run(stage_skill_files(Refuses(), ref, {"skill/a.py": b"print(1)"}))


@pytest.mark.parametrize("fresh", [False, True])
def test_backend_asks_for_a_cleared_sandbox_only_when_told(fresh):
    sent = []

    def answer(request):
        sent.append(json.loads(request.content)["fresh"])
        return httpx.Response(200, json={"workspace_id": "w1", "created": True})

    backend = RemoteDockerBackend("http://s", "t", _transport(answer))
    asyncio.run(backend.create(SandboxSpec("tenant", "user", "conversation", fresh=fresh)))
    assert sent == [fresh]


def test_workspace_calls_name_the_persons_space():
    user = User(user_id=uuid4(), username="u", roles=["r"], tenant_id=uuid4(), access_token="jwt", space_id="space-1")

    assert audit_upload_ee.workspace_auth_headers(user) == {"Authorization": "Bearer jwt", "X-Space-Id": "space-1"}
    assert "X-Space-Id" not in audit_upload_ee.workspace_auth_headers(_user())


def _agent_request(*, approval="human", **overrides):
    entry = {"tool": "builtin.run_python", "actions": [{"action": "run", "approval": approval}]}
    values = dict(action="AgentExecution", is_chat_agent=True, tool_config=[entry])
    values.update(overrides)
    return _request(**values)


def _call_request(source, **overrides):
    return _agent_request(approval="auto", is_voice_agent=True, channel="voice", voice_source=source, **overrides)


def test_a_chat_agent_gets_the_sandbox_only_with_the_run_python_action(commercial):
    assert sandbox_tool_ee.sandbox_offered(_agent_request())
    assert sandbox_tool_ee.sandbox_offered(_agent_request(is_temp_chat=True))
    assert not sandbox_tool_ee.sandbox_offered(_agent_request(tool_config=None))
    assert not sandbox_tool_ee.sandbox_offered(_agent_request(tool_config=[{"tool": "builtin.run_python", "actions": []}]))
    assert not sandbox_tool_ee.home_chat_sandbox_offered(_agent_request())


def test_only_a_signed_in_browser_call_gets_the_sandbox(commercial):
    assert sandbox_tool_ee.sandbox_offered(_call_request("Studio"))
    for source in ("Widget", "PhoneInbound", "PhoneOutbound", None):
        assert not sandbox_tool_ee.sandbox_offered(_call_request(source))


def test_a_configured_run_python_action_keeps_its_name_and_approval(commercial):
    request = _agent_request()
    assert expand_tool_config(request.tool_config) == ["run_python"]
    # no stored tool is ever looked up for the built-in entry
    assert configured_tool_roots(request.tool_config) == [] == platform_candidate_entries(request.tool_config)
    assert build_tool_approval_map(request.tool_config) == {"run_python": "human"}


def test_an_agent_keeps_run_python_bound_when_the_planner_drops_it(commercial, monkeypatch):
    async def nothing(**kwargs):
        return ToolSkillSelectionResponse(tool_names=[], skill_names=[])

    monkeypatch.setattr(graph_factory, "select_tools_and_skills", nothing)
    user, request = _user(), _agent_request()
    selector = graph_factory._create_agent_selector_node(
        model=None, tool_registry=ToolRegistry(), skill_registry=SkillRegistry(), request=request,
        user=user, explicit_tool_names=["run_python"], explicit_skill_names=None,
    )
    result = asyncio.run(selector({"metadata": {"request": request, "user": user}, "messages": []}))
    assert result["metadata"]["selected_tool_names"] == ["run_python"]


@pytest.mark.parametrize("request_of", [lambda: _call_request("Studio"), lambda: _agent_request(is_temp_chat=True)])
def test_a_call_or_test_chat_neither_restores_nor_saves_files(commercial, monkeypatch, request_of):
    async def forbidden(*args, **kwargs):
        raise AssertionError("files must not be touched")

    monkeypatch.setattr(sandbox_tool_ee, "restore_chat_files", forbidden)
    monkeypatch.setattr(sandbox_tool_ee, "save_produced_files", forbidden)
    backend = FakeBackend(result=_result(files=[ProducedFile("a.csv", 3)]))
    content, is_error = asyncio.run(sandbox_tool_ee.run_python_call(request_of(), _user(), {"code": "1"}, backend))
    assert not is_error and sandbox_tool_ee.FILES_NOT_KEPT_NOTE in json.loads(content)["notes"]


def test_a_calls_sandbox_is_removed_when_the_call_ends(commercial):
    destroyed = []

    class Backend(FakeBackend):
        async def destroy(self, ref):
            destroyed.append(ref.workspace_id)

    async def call_then_hang_up():
        request = _call_request("Studio")
        await sandbox_tool_ee.run_python_call(request, _user(), {"code": "1"}, Backend())
        await sandbox_tool_ee.release_call_sandbox(request.conversation_id)
        await sandbox_tool_ee.release_call_sandbox(request.conversation_id)

    asyncio.run(call_then_hang_up())
    assert destroyed == ["abc123"]


def test_code_that_started_is_audited_even_when_the_tool_call_is_cancelled(commercial, monkeypatch):
    audited = []
    monkeypatch.setattr(sandbox_tool_ee, "queue_run_audit", lambda entry, **kwargs: audited.append(entry))

    async def hang_up_mid_run():
        started, finish = asyncio.Event(), asyncio.Event()

        class Backend(FakeBackend):
            async def exec(self, ref, code, timeout_s, keep_variables=None):
                started.set()
                await finish.wait()
                return _result(audit_entry={"code": code})

        request = _call_request("Studio")
        tool = asyncio.ensure_future(sandbox_tool_ee.run_python_call(request, _user(), {"code": "1"}, Backend()))
        await started.wait()
        tool.cancel()
        await asyncio.sleep(0)
        finish.set()
        await sandbox_tool_ee.release_call_sandbox(request.conversation_id)

    asyncio.run(hang_up_mid_run())
    assert audited == [{"code": "1"}]


def test_the_sandbox_of_a_call_outlives_code_still_running_at_hang_up(commercial, monkeypatch):
    monkeypatch.setattr(sandbox_tool_ee, "CALL_RELEASE_WAIT_S", 0.01)
    order = []

    async def hang_up_mid_run():
        started, finish = asyncio.Event(), asyncio.Event()

        class Backend(FakeBackend):
            async def exec(self, ref, code, timeout_s, keep_variables=None):
                started.set()
                await finish.wait()
                order.append("run ended")
                return _result()

            async def destroy(self, ref):
                order.append("sandbox removed")

        request = _call_request("Studio")
        tool = asyncio.ensure_future(sandbox_tool_ee.run_python_call(request, _user(), {"code": "1"}, Backend()))
        await started.wait()
        release = asyncio.ensure_future(sandbox_tool_ee.release_call_sandbox(request.conversation_id))
        await asyncio.sleep(0.05)
        finish.set()
        await release
        await tool

    asyncio.run(hang_up_mid_run())
    assert order == ["run ended", "sandbox removed"]


def test_an_agent_run_gets_no_skill_script_files(commercial, monkeypatch):
    staged = []

    async def run(request, user, args, **kwargs):
        staged.append(kwargs["skill_files"])
        return "{}", False

    monkeypatch.setattr(tool_executor, "run_python_call", run)
    monkeypatch.setattr(tool_executor, "skill_files_for_run_python", lambda *args: {"skills/a/run.py": b"1"})
    for request in (_request(), _agent_request()):
        executor = ToolExecutor([], request, _user())
        asyncio.run(executor.try_connector("run_python", {"code": "1"}, tool_call_id="1"))
    assert staged == [{"skills/a/run.py": b"1"}, None]


def test_kept_variables_are_asked_for_and_their_loss_is_told(commercial):
    asked = []

    class Backend(FakeBackend):
        async def exec(self, ref, code, timeout_s, keep_variables=None):
            asked.append(keep_variables)
            return _result(variables_lost=len(asked) == 2)

    def run(request, **kwargs):
        return asyncio.run(sandbox_tool_ee.run_python_call(request, _user(), {"code": "1"}, Backend(), **kwargs))[0]

    kept = run(_request(keep_variables=True))
    lost = run(_request(keep_variables=True))
    run(_request())
    run(_request(keep_variables=True, is_temp_chat=False), own_process=True)
    run(_call_request("Studio"))

    assert asked == [True, True, False, None, None]
    assert '"variables_kept": true' in kept and sandbox_tool_ee.VARIABLES_LOST_NOTE not in kept
    assert sandbox_tool_ee.VARIABLES_LOST_NOTE in lost
