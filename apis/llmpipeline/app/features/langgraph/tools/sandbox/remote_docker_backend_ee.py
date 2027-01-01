from __future__ import annotations

import base64

import httpx

from app.features.langgraph.tools.sandbox.backend_ee import (
    CodeTooLarge,
    ExecResult,
    FileTooLarge,
    PathNotAllowed,
    ProducedFile,
    SandboxLimitReached,
    SandboxGone,
    SandboxQuotaReached,
    SandboxReplyLost,
    SandboxStillWaiting,
    SandboxRef,
    SandboxSpec,
    SandboxUnavailable,
    SandboxUserBusy,
)
from app.features.langgraph.tools.sandbox.session_key_ee import derive_session_key

CONNECT_TIMEOUT_S = 5.0
WALL_GRACE_S = 30.0
# IMPORTANT NOTE: the service may hold a run in its queue this long (its MAX_QUEUE_WAIT_S) before running it.
QUEUE_ALLOWANCE_S = 30.0
QUOTA_CODES = {"runs_per_minute", "workspace_runs", "workspace_daily_seconds"}


class RemoteDockerBackend:
    def __init__(self, base_url: str, token: str, client: httpx.AsyncClient | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=CONNECT_TIMEOUT_S))
        # IMPORTANT NOTE: queued automation runs each hold a connection; a shared pool could leave chat without one.
        self._runs_client = client or httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=CONNECT_TIMEOUT_S))

    async def create(self, spec: SandboxSpec) -> SandboxRef:
        key = derive_session_key(spec.tenant_id, spec.user_id)
        body = {
            "context": {
                "tenant_id": spec.tenant_id,
                "user_id": spec.user_id,
                "conversation_id": spec.conversation_id,
            },
            "fresh": spec.fresh,
        }
        data = (await self._send("PUT", f"/v1/sessions/{key}", json=body)).json()
        if not data.get("workspace_id"):
            raise SandboxUnavailable("the sandbox service sent no workspace_id")
        return SandboxRef(
            session_key=key,
            workspace_id=data["workspace_id"],
            created=bool(data.get("created")),
            previous_end=data.get("previous_end"),
        )

    async def exec(
        self, ref: SandboxRef, code: str, timeout_s: int, keep_variables: bool | None = None
    ) -> ExecResult:
        response = await self._send(
            "POST",
            f"/v1/sessions/{ref.session_key}/exec",
            json={
                "code": code,
                "timeout_s": timeout_s,
                "workspace_id": ref.workspace_id,
                "keep_variables": keep_variables,
            },
            timeout=timeout_s + WALL_GRACE_S + QUEUE_ALLOWANCE_S,
        )
        return _exec_result(response.json())

    async def run_once(
        self, tenant_id: str, user_id: str, code: str, timeout_s: int, waited_s: float = 0, inputs_json: str = "{}"
    ) -> ExecResult:
        response = await self._send(
            "POST",
            "/v1/runs",
            client=self._runs_client,
            json={
                "context": {"tenant_id": tenant_id, "user_id": user_id},
                "code": code,
                "timeout_s": timeout_s,
                "waited_s": waited_s,
                "inputs_json": inputs_json,
            },
            timeout=timeout_s + WALL_GRACE_S + QUEUE_ALLOWANCE_S,
        )
        return _exec_result(response.json())

    async def write_file(self, ref: SandboxRef, path: str, data: bytes) -> None:
        await self._send(
            "PUT",
            f"/v1/sessions/{ref.session_key}/files",
            json={"path": path, "data_b64": base64.b64encode(data).decode("ascii"), "workspace_id": ref.workspace_id},
        )

    async def read_file(self, ref: SandboxRef, path: str, max_bytes: int) -> bytes:
        response = await self._send(
            "GET",
            f"/v1/sessions/{ref.session_key}/files",
            params={"path": path, "max_bytes": max_bytes, "workspace_id": ref.workspace_id},
        )
        return response.content

    async def destroy(self, ref: SandboxRef) -> None:
        """Removes the sandbox unless another chat has taken it over since ``ref`` was made."""
        await self._send("DELETE", f"/v1/sessions/{ref.session_key}", params={"workspace_id": ref.workspace_id})

    async def _send(
        self, method: str, path: str, *, client: httpx.AsyncClient | None = None, **kwargs
    ) -> httpx.Response:
        try:
            response = await (client or self._client).request(method, self._base_url + path, headers=self._headers, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            raise SandboxUnavailable("the sandbox service is not reachable") from error
        except httpx.HTTPError as error:
            raise SandboxReplyLost("the reply of the sandbox service was lost") from error
        if response.status_code < 400:
            return response
        raise _error_for(response)


def _exec_result(data: dict) -> ExecResult:
    return ExecResult(
        stdout=data["stdout"],
        stderr=data["stderr"],
        exit_code=data["exit_code"],
        timed_out=data["timed_out"],
        oom_killed=data["oom_killed"],
        stdout_truncated=data["stdout_truncated"],
        stderr_truncated=data["stderr_truncated"],
        duration_ms=data["duration_ms"],
        workspace_reset=data["workspace_reset"],
        files=[ProducedFile(name=item["path"], size_bytes=item["size_bytes"]) for item in data["files"]],
        output_limit_hit=bool(data.get("output_limit_hit")),
        audit_entry=data.get("audit_entry"),
        waited_ms=data.get("waited_ms", 0),
        variables_lost=bool(data.get("variables_lost")),
        result_json=data.get("result_json"),
        script_error=data.get("script_error"),
    )


def _error_for(response: httpx.Response) -> Exception:
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    code = payload.get("code", "")
    if code == "user_busy":
        error = SandboxUserBusy("the user already has a sandbox running code")
    elif code == "still_waiting":
        error = SandboxStillWaiting("the run is still queued")
    elif code in QUOTA_CODES:
        error = SandboxQuotaReached(str(payload.get("message") or "Limit reached: try again later."))
    elif response.status_code == 429 or code == "limit_reached":
        error = SandboxLimitReached("the sandbox limit is reached")
    elif code == "path_not_allowed":
        error = PathNotAllowed("the path is not allowed")
    elif code == "file_too_large":
        error = FileTooLarge("the file is too large")
    elif code == "code_too_large":
        error = CodeTooLarge("the code is too large")
    elif code == "no_such_sandbox":
        error = SandboxGone("the sandbox was removed")
    elif response.status_code >= 500 and not code:
        error = SandboxReplyLost(f"the sandbox service answered {response.status_code}")
    else:
        error = SandboxUnavailable(f"the sandbox service answered {response.status_code}")
    error.audit_entry = payload.get("audit_entry")
    return error
