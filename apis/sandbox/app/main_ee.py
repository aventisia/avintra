import asyncio
import base64
import binascii
import json
import logging
import sys
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Path, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app.audit_ee import AuditLog
from app.auth_ee import require_token
from app.config import Settings, load_settings
from app.docker_runtime_ee import DockerRuntime
from app.errors_ee import SandboxError, SandboxUnavailable
from app.lifecycle_ee import SESSION_KEY_PATTERN, SandboxManager

logger = logging.getLogger("sandbox")

STATUS_BY_CODE = {
    "unavailable": 503,
    "limit_reached": 429,
    "still_waiting": 429,
    "user_busy": 429,
    "runs_per_minute": 429,
    "workspace_runs": 429,
    "workspace_daily_seconds": 429,
    "no_such_sandbox": 404,
    "path_not_allowed": 400,
    "file_too_large": 413,
}
_STANDARD_RECORD_FIELDS = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname, "msg": record.getMessage()}
        entry.update({key: value for key, value in record.__dict__.items() if key not in _STANDARD_RECORD_FIELDS})
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)


class Context(BaseModel):
    tenant_id: str = Field(max_length=100)
    user_id: str = Field(max_length=100)
    conversation_id: str = Field(max_length=100)


class CreateBody(BaseModel):
    context: Context
    fresh: bool = False


class ExecBody(BaseModel):
    code: str
    workspace_id: str = Field(min_length=1, max_length=64)
    timeout_s: int = 60
    keep_variables: bool | None = None


class RunContext(BaseModel):
    tenant_id: str = Field(max_length=100)
    user_id: str = Field(max_length=100)


class RunBody(BaseModel):
    context: RunContext
    code: str
    timeout_s: int = 60
    waited_s: float = Field(0, ge=0)
    inputs_json: str = "{}"


class WriteFileBody(BaseModel):
    path: str
    data_b64: str
    workspace_id: str = Field(min_length=1, max_length=64)


SessionKey = Annotated[str, Path(pattern=SESSION_KEY_PATTERN.pattern)]
router = APIRouter(prefix="/v1/sessions", dependencies=[Depends(require_token)])
runs_router = APIRouter(prefix="/v1/runs", dependencies=[Depends(require_token)])


def manager_of(request: Request) -> SandboxManager:
    return request.app.state.manager


@router.put("/{session_key}")
async def create_sandbox(session_key: SessionKey, body: CreateBody, request: Request):
    session, created = await manager_of(request).create(session_key, body.context.model_dump(), fresh=body.fresh)
    return {
        "sandbox_id": session.container_id[:12],
        "workspace_id": session.workspace_id,
        "created": created,
        "previous_end": session.previous_end if session.run_number == 0 else None,
    }


@router.post("/{session_key}/exec")
async def exec_code(session_key: SessionKey, body: ExecBody, request: Request):
    settings: Settings = request.app.state.settings
    if len(body.code.encode("utf-8")) > settings.max_code_bytes:
        return _code_too_large()
    report = await manager_of(request).exec(
        session_key, body.workspace_id, body.code, _clamped(body.timeout_s, settings), body.keep_variables
    )
    return asdict(report)


def _inputs_error(inputs_json: str, settings: Settings) -> JSONResponse | None:
    if len(inputs_json.encode("utf-8", "replace")) > settings.max_inputs_bytes:
        return JSONResponse(status_code=413, content={"code": "inputs_too_large", "message": "the inputs are too large"})
    try:
        if isinstance(json.loads(inputs_json.encode("utf-8")), dict):
            return None
    except (ValueError, RecursionError):
        pass
    return JSONResponse(status_code=400, content={"code": "bad_request", "message": "inputs_json is not a JSON object"})


def _code_too_large() -> JSONResponse:
    return JSONResponse(status_code=413, content={"code": "code_too_large", "message": "the code is too large"})


def _clamped(timeout_s: int, settings: Settings) -> int:
    return max(1, min(timeout_s, settings.max_timeout_s))


@runs_router.post("")
async def run_once(body: RunBody, request: Request):
    settings: Settings = request.app.state.settings
    if len(body.code.encode("utf-8")) > settings.max_code_bytes:
        return _code_too_large()
    inputs_error = _inputs_error(body.inputs_json, settings)
    if inputs_error:
        return inputs_error
    report, waited_ms = await manager_of(request).run_once(
        body.context.model_dump(), body.code, _clamped(body.timeout_s, settings), body.waited_s, body.inputs_json
    )
    return {**asdict(report), "waited_ms": waited_ms}


@router.put("/{session_key}/files")
async def write_file(session_key: SessionKey, body: WriteFileBody, request: Request):
    try:
        data = base64.b64decode(body.data_b64, validate=True)
    except binascii.Error:
        return JSONResponse(status_code=400, content={"code": "bad_request", "message": "data_b64 is not base64"})
    await manager_of(request).write_file(session_key, body.workspace_id, body.path, data)
    return {"size_bytes": len(data)}


@router.get("/{session_key}/files")
async def read_file(
    session_key: SessionKey,
    request: Request,
    path: str = Query(...),
    workspace_id: str = Query(..., min_length=1, max_length=64),
    max_bytes: int = Query(10 * 1024 * 1024, ge=1),
):
    data = await manager_of(request).read_file(session_key, workspace_id, path, max_bytes)
    return Response(content=data, media_type="application/octet-stream")


@router.delete("/{session_key}")
async def destroy_sandbox(
    session_key: SessionKey, request: Request, workspace_id: str | None = Query(None, min_length=1, max_length=64)
):
    return {"destroyed": await manager_of(request).destroy(session_key, workspace_id)}


def create_app(settings: Settings | None = None, runtime: DockerRuntime | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging()
        app.state.settings = settings or load_settings()
        app.state.runtime = runtime or DockerRuntime(app.state.settings)
        audit = AuditLog(app.state.settings.audit_code_bytes)
        app.state.manager = SandboxManager(app.state.settings, app.state.runtime, audit)
        if app.state.settings.runtime != "runsc":
            logger.warning("sandboxes run on %s, not gVisor; development only", app.state.settings.runtime, extra={"event": "weak_runtime"})
        try:
            await app.state.manager.startup_sweep()
        except SandboxUnavailable:
            logger.exception("docker is not reachable at startup", extra={"event": "startup_sweep_failed"})
        background = asyncio.create_task(app.state.manager.run_background())
        yield
        background.cancel()
        await app.state.runtime.close()

    app = FastAPI(title="Avintra sandbox API", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router)
    app.include_router(runs_router)

    @app.exception_handler(SandboxError)
    async def sandbox_error(_: Request, error: SandboxError):
        content = {"code": error.code, "message": str(error)}
        entry = getattr(error, "audit_entry", None)
        if entry is not None:
            content["audit_entry"] = entry
        return JSONResponse(status_code=STATUS_BY_CODE.get(error.code, 500), content=content)

    @app.get("/metrics", dependencies=[Depends(require_token)], response_class=PlainTextResponse)
    async def metrics(request: Request):
        return request.app.state.manager.metrics()

    @app.get("/healthz")
    async def healthz(request: Request):
        settings: Settings = request.app.state.settings
        try:
            runtimes = await request.app.state.runtime.available_runtimes()
        except SandboxUnavailable:
            return JSONResponse(status_code=503, content={"status": "docker_unreachable"})
        if settings.runtime not in runtimes:
            return JSONResponse(status_code=503, content={"status": "runtime_missing", "runtime": settings.runtime})
        return {"status": "ok", "runtime": settings.runtime, "live": len(request.app.state.manager.sessions)}

    return app
