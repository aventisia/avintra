"""Execute built-in Microsoft 365 tool calls against WorkspaceAPIs."""

from __future__ import annotations

import asyncio
import base64
import json
import tempfile
from pathlib import Path
from typing import Any

import chardet
import httpx
from langchain_core.tools import BaseTool

from app.core.config import settings, workspace_api_url
from app.features.auth.authenticated_user import User
from app.features.langgraph.tools.tool_config_utils import (
    M365_TOOL_ROOTS,
    OUTLOOK_TOOL_ROOT,
    field,
)

MAX_RESULT_CHARS = 100_000
MAX_ERROR_CHARS = 2_000
TRUNCATION_NOTE = "\n\n[Shortened: the rest of this result is too long to read.]"
_DOCUMENT_EXTENSIONS = frozenset({".pdf", ".docx", ".xlsx"})


class M365ToolError(Exception):
    """A Microsoft 365 tool call that failed with a model-safe reason."""


def split_m365_tool_name(tool_name: str) -> tuple[str, str] | None:
    for root in M365_TOOL_ROOTS:
        if tool_name.startswith(f"{root}_"):
            return root, tool_name.removeprefix(f"{root}_")
    return None


def with_allowed_addresses(tool: BaseTool, tool_config: list[Any] | None) -> BaseTool:
    """Return the tool with the agent's mailboxes or sites named in its description."""

    parts = split_m365_tool_name(tool.name)
    if parts is None:
        return tool
    root, action = parts
    addresses: list[str] = []
    for config in tool_config or []:
        if str(field(config, "tool", "") or "").strip().lower() != root:
            continue
        if not any(
            str(field(entry, "action", "") or "").strip() == action
            for entry in field(config, "actions", []) or []
        ):
            continue
        addresses.extend(
            address
            for address in field(config, "addresses", []) or []
            if address not in addresses
        )
    if not addresses:
        return tool
    noun = "mailbox" if root == OUTLOOK_TOOL_ROOT else "site"
    return tool.model_copy(
        update={
            "description": (
                f"{tool.description}\n\nAllowed {noun} values, and no others: "
                f"{', '.join(addresses)}"
            )
        }
    )


async def execute_m365_tool_call(
    tool_name: str,
    args: dict[str, Any],
    user: User,
    agent_id: str,
) -> str:
    parts = split_m365_tool_name(tool_name)
    if parts is None:
        raise M365ToolError(f"Unknown Microsoft 365 tool '{tool_name}'.")
    root, action = parts
    if not user.access_token:
        raise M365ToolError("User authentication context missing for the Microsoft 365 tool.")

    arguments = {key: value for key, value in args.items() if value is not None}
    address = arguments.pop("mailbox" if root == OUTLOOK_TOOL_ROOT else "site", None)

    headers = {
        "Authorization": f"Bearer {user.access_token}",
        "X-Env-Type": user.env_type or "dev",
    }
    if user.space_id:
        headers["X-Space-Id"] = user.space_id
    if user.queue_run_claim:
        headers["X-Queue-Run-Claim"] = user.queue_run_claim

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(90.0),
            verify=settings.SSL_VERIFY,
        ) as client:
            response = await client.post(
                f"{workspace_api_url().rstrip('/')}/cloud-connector/m365/agent-tool/run",
                json={
                    "agentId": agent_id,
                    "tool": root,
                    "action": action,
                    "address": address,
                    "arguments": arguments,
                },
                headers=headers,
            )
    except httpx.RequestError as exc:
        raise M365ToolError(f"Could not reach Microsoft 365: {exc}") from exc

    failure = f"Microsoft 365 action failed with status {response.status_code}."
    if response.status_code >= 400:
        raise M365ToolError(response.text.strip()[:MAX_ERROR_CHARS] or failure)
    try:
        body = response.json()
    except ValueError as exc:
        raise M365ToolError(failure) from exc
    if not isinstance(body, dict):
        raise M365ToolError(failure)

    result = (body.get("data") or {}).get("response")
    if action == "download_file":
        content = await asyncio.to_thread(_file_text, result or {})
    else:
        content = json.dumps(result, ensure_ascii=False)
    if len(content) > MAX_RESULT_CHARS:
        return content[:MAX_RESULT_CHARS] + TRUNCATION_NOTE
    return content


def _file_text(file: dict[str, Any]) -> str:
    name = str(file.get("name") or "")
    raw = base64.b64decode(file.get("base64") or "")
    extension = Path(name).suffix.lower()
    if extension in _DOCUMENT_EXTENSIONS:
        text = _document_text(raw, extension, name)
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode(chardet.detect(raw)["encoding"] or "utf-8", errors="replace")
    if not text.strip():
        return f"No readable text was found in '{name}'."
    return f"File: {name}\n\n{text}"


def _document_text(raw: bytes, extension: str, name: str) -> str:
    from app.features.extract_file_text.extract_file_text_service import (
        extract_text_from_file,
    )

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / f"document{extension}"
        path.write_bytes(raw)
        try:
            return extract_text_from_file(str(path))
        except Exception as exc:
            raise M365ToolError(
                f"Could not read the text of '{name}'. It may be damaged or password protected."
            ) from exc
