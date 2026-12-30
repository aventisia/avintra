"""Saved chat automations: a script plus the read-only connector calls that feed it.

``execute_automation`` is the one run path, used by the trial run before saving and by Run again.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
from langchain_core.tools import tool

from app.core.config import settings, workspace_api_url
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.services.tool_approval import canonical_tool_name
from app.features.langgraph.tools.sandbox.artifact_restore_ee import restore_chat_files
from app.features.langgraph.tools.sandbox.artifact_upload_ee import (
    MAX_ARTIFACT_BYTES,
    OUTPUTS_DIR,
    artifact_name,
    content_type_of,
    save_produced_files,
)
from app.features.langgraph.tools.sandbox.attachment_staging_ee import INPUTS_DIR
from app.features.langgraph.tools.sandbox.audit_upload_ee import (
    issue_workspace_token,
    queue_run_audit,
    workspace_auth_headers,
)
from app.features.langgraph.tools.sandbox.backend_ee import (
    ExecResult,
    SandboxBackend,
    SandboxError,
    SandboxLimitReached,
    SandboxQuotaReached,
    SandboxRef,
    SandboxSpec,
    SandboxUserBusy,
)
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import (
    MAX_STREAM_CHARS,
    MAX_TIMEOUT_S,
    get_backend,
    home_chat_sandbox_offered,
)
from app.features.langgraph.tools.sandbox.sandbox_claim_ee import automation_run
from app.features.langgraph.tools.tool_config_utils import expand_tool_config, field, tool_source
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.llm_providers.services.corsair_sidecar_service import (
    CorsairSidecarServiceError,
    invoke_corsair_tool,
    parse_corsair_tool_name,
)

SAVE_AUTOMATION_TOOL_NAME = "save_automation"
AUDIT_MARKER = "# AVINTRA-AUTOMATION-RUN"
AUTOMATION_TOKEN_HEADER = "X-Automation-Token"
AUTOMATION_TOKEN_AUDIENCE = "chat-automations"
MAX_SOURCES = 10
MAX_ITEMS = 50
FETCH_TIMEOUT_S = 240
MAX_SOURCE_BYTES = MAX_ARTIFACT_BYTES
SOURCE_NAME = re.compile(r"[a-z0-9_-]{1,40}")
PLACEHOLDER = re.compile(
    r"\{\{\s*(today|now|input\.\w+)\s*(?:-\s*(\d{1,5})([dh]))?\s*(?:\|\s*([^}]+?))?\s*\}\}"
)
BUSY_MESSAGE = "The code sandbox is busy. Try again when the current run finishes."


class AutomationError(Exception):
    pass


@dataclass(frozen=True)
class AutomationRun:
    ref: SandboxRef
    result: ExecResult


@tool
async def save_automation(
    name: str,
    script: str,
    files: list[str],
    sources: list[dict] | None = None,
    inputs: dict | None = None,
) -> dict:
    """
    Save a script as an automation, so the user can press Run again to rebuild its files on today's data
    without asking you. Use it after building a dashboard or report with a script, when the user asks or when
    they are likely to want it again. Call it again, with the whole script, whenever you change the script or
    the design, or the automation keeps running the old one.

    The platform first runs the script once in a cleared sandbox, exactly as Run again will. Only if that run
    succeeds are the files saved to the chat and the automation stored.

    The script must not contain any fetched data. List every piece of outside data in ``sources``; before
    each run the platform writes each one to /workspace/inputs/sources/<source name>.json and writes
    ``inputs`` to /workspace/inputs/inputs.json. Only connector actions that read data can be sources. If the
    result needs data that cannot be fetched again this way (web search, a custom tool, figures from the
    conversation), do NOT call this tool: tell the user which data blocks an automation.

    Args:
        name: Short name of the automation.
        script: The complete Python program. It writes the listed files under /workspace/outputs/.
        files: Paths of those files relative to /workspace/outputs/.
        sources: Each is {"name": "emails", "label": "Outlook: messages from the last 7 days",
            "tool": <connector action tool name>, "arguments": {...}}. The file then holds the action's data.
            When the action only lists items, add "for_each": {"items": "messages", "tool": <read action>,
            "id": "id", "argument": "id", "arguments": {...}} to read each of the first 50 items; the file
            then holds {"list": ..., "items": [...]}.
            Argument text may use {{today}}, {{today-7d}}, {{now-24h}}, {{today-7d|%Y/%m/%d}} or
            {{input.keyword}}, resolved on every run.
        inputs: Simple values the user may ask you to change, such as {"keyword": "invoice"}.

    Returns:
        Whether it was saved, or why not.
    """

    # IMPORTANT NOTE: the call is executed by ToolExecutor, which has the signed-in user and the conversation.
    return {"status": "requires_backend_execution", "message": "Tool call will be executed by the backend sandbox."}


def resolve_placeholders(value, inputs: dict, now: datetime):
    if isinstance(value, dict):
        return {key: resolve_placeholders(item, inputs, now) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_placeholders(item, inputs, now) for item in value]
    if not isinstance(value, str):
        return value

    def replace(match: re.Match) -> str:
        base, amount, unit, pattern = match.groups()
        if base.startswith("input."):
            key = base.removeprefix("input.")
            if key not in inputs:
                raise AutomationError(f"The input '{key}' has no value.")
            return str(inputs[key])
        offset = timedelta(**{"days" if unit == "d" else "hours": int(amount)}) if amount else timedelta()
        default = "%Y-%m-%d" if base == "today" else "%Y-%m-%dT%H:%M:%SZ"
        return (now - offset).strftime(pattern or default)

    return PLACEHOLDER.sub(replace, value)


def _connector_for(request: LLMRequest, tool_name: str, user_tool_id: str | None):
    """The one configured connector that may run this action for this person now."""

    path = canonical_tool_name(tool_name)
    for config in request.tool_config or []:
        if tool_source(config) != "platform" or path not in expand_tool_config([config]):
            continue
        if user_tool_id is None or str(field(config, "user_tool_id")) == user_tool_id:
            return path, config
    plugin = path.split(".")[0].split("_")[0]
    raise AutomationError(
        f"{plugin}: the action {tool_name} is not available. The connector is disconnected, "
        "the action is blocked, or it is not a connector action."
    )


async def _read(request: LLMRequest, user: User, config, path: str, arguments: dict):
    scoped = request.model_copy(update={"tool_config": [config]})
    try:
        response = await invoke_corsair_tool(path, arguments, scoped, user, read_only=True)
    except CorsairSidecarServiceError as exc:
        raise AutomationError(f"{parse_corsair_tool_name(path)[0]}: {exc}") from exc
    if not response.get("success", False):
        raise AutomationError(f"{parse_corsair_tool_name(path)[0]}: {response.get('error') or 'the read failed'}")
    return response.get("data")


async def _fetch_source(request: LLMRequest, user: User, source: dict, inputs: dict, now: datetime):
    path, config = _connector_for(request, source["tool"], source.get("user_tool_id"))
    arguments = resolve_placeholders(source.get("arguments") or {}, inputs, now)
    data = await _read(request, user, config, path, arguments)
    each = source.get("for_each")
    if not each:
        return data

    listed = data
    for key in str(each.get("items") or "").split("."):
        listed = listed.get(key) if isinstance(listed, dict) and key else listed
    if listed is None:
        listed = []
    if not isinstance(listed, list):
        raise AutomationError(f"The source '{source['name']}' did not return a list to read item by item.")

    each_path, each_config = _connector_for(request, each["tool"], source.get("user_tool_id"))
    shared = resolve_placeholders(each.get("arguments") or {}, inputs, now)
    items = []
    for item in listed[:MAX_ITEMS]:
        item_id = item.get(each.get("id") or "id") if isinstance(item, dict) else item
        if item_id is None:
            raise AutomationError(f"An item of the source '{source['name']}' has no '{each.get('id') or 'id'}' field.")
        arguments = {**shared, each.get("argument") or "id": item_id}
        items.append(await _read(request, user, each_config, each_path, arguments))
    return {"list": data, "items": items}


async def _fetch_all(request: LLMRequest, user: User, definition: dict, now: datetime) -> dict[str, bytes]:
    """The files the script reads, by sandbox path, within one deadline for all sources."""

    files = {f"{INPUTS_DIR}/inputs.json": json.dumps(definition["inputs"], default=str).encode("utf-8")}
    try:
        async with asyncio.timeout(FETCH_TIMEOUT_S):
            for source in definition["sources"]:
                data = await _fetch_source(request, user, source, definition["inputs"], now)
                encoded = json.dumps(data, default=str).encode("utf-8")
                if len(encoded) > MAX_SOURCE_BYTES:
                    raise AutomationError(
                        f"The source '{source['name']}' returned more than 10 MB. Narrow what it reads."
                    )
                files[f"{INPUTS_DIR}/sources/{source['name']}.json"] = encoded
    except TimeoutError as exc:
        raise AutomationError(
            f"Reading the data sources took more than {FETCH_TIMEOUT_S // 60} minutes and was stopped."
        ) from exc
    return files


def expand_source_calls(tool_calls: list[dict] | None) -> list[dict] | None:
    """Add each connector read a paused ``save_automation`` call would make, so approval resume re-checks it."""

    if tool_calls is None:
        return None
    expanded = list(tool_calls)
    for call in tool_calls:
        if not isinstance(call, dict) or call.get("name") != SAVE_AUTOMATION_TOOL_NAME:
            continue
        for source in (call.get("args") or {}).get("sources") or []:
            if not isinstance(source, dict):
                continue
            each = source.get("for_each")
            for tool_name in (source.get("tool"), each.get("tool") if isinstance(each, dict) else None):
                if isinstance(tool_name, str):
                    expanded.append({"id": call.get("id"), "name": tool_name})
    return expanded


def validate_definition(request: LLMRequest, definition: dict) -> dict:
    """Check the shape and pin each source to the connector that will serve it."""

    script, files = definition.get("script"), definition.get("files")
    sources = definition.get("sources") or []
    inputs = definition.get("inputs") or {}
    if not isinstance(script, str) or not script.strip():
        raise AutomationError("No script was given.")
    if not isinstance(files, list) or not files or not all(isinstance(path, str) and path for path in files):
        raise AutomationError("List the files the script writes under /workspace/outputs/.")
    if any(content_type_of(path) is None for path in files):
        raise AutomationError("A listed file has a type the chat cannot show.")
    if not isinstance(inputs, dict) or not isinstance(sources, list) or len(sources) > MAX_SOURCES:
        raise AutomationError(f"Send inputs as an object and at most {MAX_SOURCES} sources.")

    pinned, names = [], set()
    for source in sources:
        name = source.get("name") if isinstance(source, dict) else None
        if not isinstance(name, str) or not SOURCE_NAME.fullmatch(name) or name in names:
            raise AutomationError("Each source needs a unique name of lowercase letters, digits, - or _.")
        each = source.get("for_each")
        bad_each = each is not None and not (
            isinstance(each, dict)
            and isinstance(each.get("tool"), str)
            and isinstance(each.get("arguments") or {}, dict)
        )
        if not isinstance(source.get("label") or "", str):
            raise AutomationError(f"The label of the source '{name}' must be text.")
        if not isinstance(source.get("arguments") or {}, dict):
            raise AutomationError(f"The arguments of the source '{name}' must be an object.")
        if not isinstance(source.get("tool"), str) or bad_each:
            raise AutomationError(f"The source '{name}' names no connector action.")
        names.add(name)
        _, config = _connector_for(request, source["tool"], source.get("user_tool_id"))
        user_tool_id = field(config, "user_tool_id")
        pinned.append({**source, "user_tool_id": str(user_tool_id) if user_tool_id else None})
    return {"script": script, "files": files, "sources": pinned, "inputs": inputs, "name": definition.get("name")}


async def execute_automation(
    request: LLMRequest, user: User, definition: dict, backend: SandboxBackend, trigger: str
) -> AutomationRun:
    """Fetch every source, then run the script in a cleared sandbox. Raises ``AutomationError``.

    The caller holds ``automation_run`` until it has read the files.
    """

    if not home_chat_sandbox_offered(request):
        raise AutomationError("The code sandbox is not available.")
    try:
        data = await _fetch_all(request, user, definition, datetime.now(timezone.utc))
        spec = SandboxSpec(str(user.tenant_id), str(user.user_id), request.conversation_id, fresh=True)
        ref = await backend.create(spec)
        await restore_chat_files(backend, ref, user, request.conversation_id)
        for path, content in data.items():
            await backend.write_file(ref, path, content)
        result = await backend.exec(ref, f"{AUDIT_MARKER} {trigger}\n{definition['script']}", MAX_TIMEOUT_S)
        queue_run_audit(result.audit_entry, user=user)
    except SandboxQuotaReached as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        raise AutomationError(str(exc)) from exc
    except (SandboxUserBusy, SandboxLimitReached) as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        raise AutomationError(BUSY_MESSAGE) from exc
    except SandboxError as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        logger.warning("automation run failed in the sandbox: %s", type(exc).__name__)
        raise AutomationError("The code sandbox could not run this automation.") from exc
    return AutomationRun(ref, result)


def failure_of(run: AutomationRun, files: list[str]) -> str | None:
    result = run.result
    if result.timed_out:
        return f"The run passed the {MAX_TIMEOUT_S} second limit and was stopped."
    if result.oom_killed:
        return "The run used more memory than allowed and was stopped."
    if result.output_limit_hit:
        return "The run printed more than the output limit and was stopped."
    if result.exit_code != 0:
        return result.stderr[-2000:] or f"The script stopped with exit code {result.exit_code}."
    produced = {item.name: item.size_bytes for item in result.files}
    missing = [path for path in files if not 0 < produced.get(path, 0) <= MAX_ARTIFACT_BYTES]
    if missing:
        return f"The script did not write these files (up to 10 MB each): {', '.join(missing)}."
    return None


async def run_saved_automation(
    request: LLMRequest, user: User, definition: dict, backend: SandboxBackend | None = None
) -> dict:
    """Run again: the outcome and the files' bytes. Never adds a chat file or a version."""

    backend = backend or get_backend()
    outcome = {"status": "failed", "error": None, "stdout": "", "durationMs": 0, "files": []}
    try:
        with automation_run(user):
            run = await execute_automation(request, user, definition, backend, "Run again")
            outcome |= {"stdout": run.result.stdout[:MAX_STREAM_CHARS], "durationMs": run.result.duration_ms}
            error = failure_of(run, definition["files"])
            if error:
                return outcome | {"error": error}
            files = []
            for path in definition["files"]:
                content = await backend.read_file(run.ref, f"{OUTPUTS_DIR}/{path}", MAX_ARTIFACT_BYTES)
                files.append(
                    {
                        "outputName": path,
                        "contentType": content_type_of(path),
                        "data": base64.b64encode(content).decode("ascii"),
                    }
                )
        return outcome | {"status": "succeeded", "files": files}
    except AutomationError as exc:
        return outcome | {"error": str(exc)}
    except SandboxUserBusy:
        return outcome | {"error": BUSY_MESSAGE}
    except SandboxError:
        return outcome | {"error": "The result could not be read from the sandbox."}


def workspace_headers(user: User) -> dict[str, str]:
    return {
        **workspace_auth_headers(user),
        AUTOMATION_TOKEN_HEADER: issue_workspace_token(user, AUTOMATION_TOKEN_AUDIENCE),
        "X-Env-Type": user.env_type,
    }


async def _store(user: User, conversation_id: str, definition: dict) -> bool:
    body = {
        "conversationId": str(UUID(conversation_id)),
        "files": [{"name": artifact_name(path), "outputName": path} for path in definition["files"]],
        "definition": json.dumps(definition),
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0), verify=settings.SSL_VERIFY) as client:
            response = await client.post(
                f"{workspace_api_url()}/assist/chat-automations", json=body, headers=workspace_headers(user)
            )
    except httpx.HTTPError:
        return False
    return response.status_code < 400


async def save_automation_call(
    request: LLMRequest | None, user: User | None, args: dict, backend: SandboxBackend | None = None
) -> tuple[str, bool]:
    if not home_chat_sandbox_offered(request) or not isinstance(user, User):
        return "Automations are not available for this conversation.", True
    backend = backend or get_backend()
    try:
        definition = validate_definition(request, args)
        with automation_run(user):
            run = await execute_automation(request, user, definition, backend, "trial before saving")
            error = failure_of(run, definition["files"])
            if error:
                return f"Not saved: the trial run failed. {error}", True
            outcomes = await save_produced_files(
                backend, run.ref, run.result.files, user=user, conversation_id=request.conversation_id
            )
    except AutomationError as exc:
        return f"Not saved. {exc}", True
    except SandboxUserBusy:
        return f"Not saved. {BUSY_MESSAGE}", True

    saved = [item.name for item in outcomes if item.saved]
    if not {artifact_name(path) for path in definition["files"]} <= set(saved):
        return "Not saved: the files could not be saved to the chat.", True
    if not await _store(user, request.conversation_id, definition):
        return f"The files were saved ({', '.join(saved)}), but the automation could not be saved.", True
    return json.dumps({"saved": True, "files_saved_to_chat": saved, "stdout": run.result.stdout[:2000]}), False
