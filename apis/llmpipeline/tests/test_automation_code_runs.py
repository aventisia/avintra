import asyncio
import hashlib
import json
import time
from uuid import uuid4

import httpx
import jwt as pyjwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings
from app.features.langgraph.tools.sandbox import automation_routes_ee as routes
from app.features.langgraph.tools.sandbox.backend_ee import (
    ExecResult,
    SandboxLimitReached,
    SandboxQuotaReached,
    SandboxReplyLost,
    SandboxStillWaiting,
    SandboxUnavailable,
)
from app.features.langgraph.tools.sandbox.remote_docker_backend_ee import RemoteDockerBackend

USER, TENANT = uuid4(), uuid4()
BASE = f"https://{settings.APP_BASE_URL}"
CODE = "print(1)"


def _token(audience: str, code: str | None = None, inputs: str = "{}", **claims) -> str:
    now = int(time.time())
    payload = {"iss": BASE, "aud": audience, "iat": now, "exp": now + 30, "uid": str(USER), "tid": str(TENANT), **claims}
    if code is not None:
        payload["code_sha256"] = hashlib.sha256(code.encode()).hexdigest()
        payload["inputs_sha256"] = hashlib.sha256(inputs.encode()).hexdigest()
    return pyjwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS512")


def _headers(run_token: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {_token(BASE, tntid=str(TENANT), uname='u')}"}
    if run_token:
        headers[routes.CODE_RUN_TOKEN_HEADER] = run_token
    return headers


class Backend:
    def __init__(self, failure=None):
        self.runs = []
        self.inputs = []
        self.failure = failure

    async def run_once(self, tenant_id, user_id, code, timeout_s, waited_s=0, inputs_json="{}"):
        if self.failure:
            raise self.failure
        self.runs.append((tenant_id, user_id, code, timeout_s))
        self.inputs.append(inputs_json)
        return ExecResult("1\n", "", 0, False, False, False, False, 5, False, audit_entry={"code": code}, waited_ms=7)


@pytest.fixture
def backend(monkeypatch):
    fake = Backend()
    monkeypatch.setattr(routes, "get_backend", lambda: fake)
    monkeypatch.setattr(routes, "_available", lambda: True)
    return fake


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def _post(client, run_token, code=CODE, timeout_s=9):
    body = {"code": code, "timeout_s": timeout_s}
    return client.post("/automation-code-runs", json=body, headers=_headers(run_token))


def test_a_signed_run_returns_the_output_the_wait_and_the_audit_entry(client, backend):
    answer = _post(client, _token(f"{BASE}/automation-code-runs", CODE)).json()
    assert (answer["error"], answer["stdout"], answer["waited_ms"]) == (None, "1\n", 7)
    assert answer["audit_entry"] == {"code": CODE}
    assert backend.runs == [(str(TENANT), str(USER), CODE, 9)]


@pytest.mark.parametrize(
    "run_token",
    [
        None,
        _token(BASE, CODE),
        _token(f"{BASE}/code-audit", CODE),
        _token(f"{BASE}/automation-code-runs", "print(2)"),
        _token(f"{BASE}/automation-code-runs", CODE, uid=str(uuid4())),
        _token(f"{BASE}/automation-code-runs", CODE, tid=str(uuid4())),
        _token(f"{BASE}/automation-code-runs", CODE, exp=int(time.time()) - 60),
    ],
    ids=["none", "sign-in", "audit", "other-code", "other-person", "other-workspace", "expired"],
)
def test_a_person_cannot_run_code_without_the_workspace_signature(client, backend, run_token):
    assert _post(client, run_token).status_code == 403
    assert not backend.runs


def test_inputs_reach_the_sandbox_only_as_the_workspace_signed_them(client, backend):
    signed = '{"mail": "a"}'
    token = _token(f"{BASE}/automation-code-runs", CODE, inputs=signed)
    body = {"code": CODE, "timeout_s": 9, "inputs_json": '{"mail": "b"}'}
    assert client.post("/automation-code-runs", json=body, headers=_headers(token)).status_code == 403
    body["inputs_json"] = signed
    answer = client.post("/automation-code-runs", json=body, headers=_headers(token)).json()
    assert answer["result_json"] is None and answer["script_error"] is None
    assert backend.inputs == [signed]


def test_nothing_runs_where_the_sandbox_is_off(client, backend, monkeypatch):
    monkeypatch.setattr(routes, "_available", lambda: False)
    assert _post(client, _token(f"{BASE}/automation-code-runs", CODE)).status_code == 403
    assert not backend.runs


@pytest.mark.parametrize(
    "failure,message",
    [
        (SandboxLimitReached("limit"), routes.CODE_RUN_BUSY_MESSAGE),
        (SandboxQuotaReached("Limit reached: today."), "Limit reached: today."),
        (SandboxUnavailable("down"), "The code sandbox could not run this code."),
    ],
)
def test_a_run_that_cannot_happen_says_why(client, backend, failure, message):
    failure.audit_entry = None
    backend.failure = failure
    assert _post(client, _token(f"{BASE}/automation-code-runs", CODE)).json() == {"error": message, "audit_entry": None}


def test_a_queued_run_is_asked_for_again(client, backend):
    backend.failure = SandboxStillWaiting("queued")
    assert _post(client, _token(f"{BASE}/automation-code-runs", CODE)).json() == {"retry": True}


def test_a_reply_lost_after_sending_is_not_answered_as_a_refusal(client, backend):
    backend.failure = SandboxReplyLost("lost")
    assert _post(client, _token(f"{BASE}/automation-code-runs", CODE)).status_code == 502


@pytest.mark.parametrize(
    "answer, raised",
    [
        (httpx.Response(429, json={"code": "still_waiting"}), SandboxStillWaiting),
        (httpx.Response(504, text="gateway timeout"), SandboxReplyLost),
        (httpx.ReadTimeout("slow"), SandboxReplyLost),
        (httpx.ConnectError("down"), SandboxUnavailable),
    ],
)
def test_client_tells_queued_lost_and_unreachable_apart(answer, raised):
    def handler(_):
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    backend = RemoteDockerBackend("http://sandbox", "token", client=client)
    with pytest.raises(raised) as error:
        asyncio.run(backend.run_once("t", "u", "print(1)", 5))
    assert type(error.value) is raised


@pytest.mark.parametrize("asked, used", [(-59, 1), (60, 60), (999, 120)])
def test_the_time_limit_is_kept_in_range(client, backend, asked, used):
    _post(client, _token(f"{BASE}/automation-code-runs", CODE), timeout_s=asked)
    assert backend.runs[0][3] == used


def test_client_sends_the_inputs_and_returns_the_scripts_result():
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "stdout": "",
                "stderr": "",
                "exit_code": 0,
                "timed_out": False,
                "oom_killed": False,
                "stdout_truncated": False,
                "stderr_truncated": False,
                "duration_ms": 1,
                "workspace_reset": False,
                "files": [],
                "result_json": '{"total": 3}',
                "script_error": "Line 2: boom",
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    backend = RemoteDockerBackend("http://sandbox", "token", client=client)
    result = asyncio.run(backend.run_once("tenant", "user", CODE, 9, inputs_json='{"a": 1}'))

    assert sent["inputs_json"] == '{"a": 1}'
    assert result.result_json == '{"total": 3}'
    assert result.script_error == "Line 2: boom"
