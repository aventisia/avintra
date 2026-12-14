from __future__ import annotations

import asyncio
import base64
import binascii
from collections import OrderedDict
from dataclasses import dataclass, field
from uuid import UUID

import httpx

from app.core.config import settings, workspace_api_url
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.tools.sandbox.artifact_upload_ee import MAX_ARTIFACT_BYTES, OUTPUTS_DIR, artifact_name
from app.features.langgraph.tools.sandbox.backend_ee import FileTooLarge, PathNotAllowed, SandboxBackend, SandboxError, SandboxRef
from app.features.langgraph.tools.sandbox.workspace_memory_ee import remember

MAX_RESTORED_FILES = 20
MAX_RESTORED_TOTAL_BYTES = 100 * 1024 * 1024
MAX_FILE_NAME_BYTES = 255
RESTORE_DEADLINE_S = 45
MAX_REPORTED_SKIPPED = 20
REMEMBERED_WORKSPACES = 512
GENERATED_ORIGIN = "Generated"

_restored: OrderedDict[str, None] = OrderedDict()


@dataclass
class RestoreReport:
    restored: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    unreachable: bool = False


class _ChatFilesUnreachable(Exception):
    pass


async def restore_chat_files(
    backend: SandboxBackend, ref: SandboxRef, user: User, conversation_id: str | None
) -> RestoreReport:
    report = RestoreReport()
    if ref.workspace_id in _restored:
        return report
    try:
        conversation_guid = str(UUID(conversation_id or ""))
    except ValueError:
        return report

    try:
        async with asyncio.timeout(RESTORE_DEADLINE_S):
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0), verify=settings.SSL_VERIFY) as client:
                candidates = await _latest_generated_files(client, user, conversation_guid)
                await _copy(client, backend, ref, user, candidates, report)
    except TimeoutError:
        logger.warning("restoring the chat's files into the sandbox took too long")
        report.unreachable = True
        remember(_restored, ref.workspace_id, None, REMEMBERED_WORKSPACES)
        return report
    except _ChatFilesUnreachable:
        logger.warning("could not read the chat's files to restore them into the sandbox")
        report.unreachable = True
        return report
    except SandboxError:
        logger.warning("could not copy the chat's files into the sandbox")
        report.unreachable = True
        return report

    remember(_restored, ref.workspace_id, None, REMEMBERED_WORKSPACES)
    return report


async def _latest_generated_files(client: httpx.AsyncClient, user: User, conversation_guid: str) -> list[dict]:
    response = await _get(client, user, f"/assist/chat-artifacts/list/{conversation_guid}")
    if response.status_code == 404:
        return []
    latest: dict[str, dict] = {}
    for item in _items(response):
        name = item.get("name")
        version = item.get("versionNumber")
        if item.get("origin") != GENERATED_ORIGIN or not isinstance(name, str) or not isinstance(version, int):
            continue
        key = name.lower()
        if key not in latest or version > latest[key]["versionNumber"]:
            latest[key] = item
    return sorted(latest.values(), key=lambda item: str(item.get("createdOn") or ""), reverse=True)


async def _copy(
    client: httpx.AsyncClient,
    backend: SandboxBackend,
    ref: SandboxRef,
    user: User,
    candidates: list[dict],
    report: RestoreReport,
) -> None:
    total = 0
    for item in candidates:
        name = artifact_name(item["name"])
        size = item.get("sizeBytes")
        problem = _problem(name, size, len(report.restored), total)
        if problem:
            _skip(report, item["name"], problem)
            continue
        data = _decode_data_url(item.get("blobPath")) or await _download(client, user, item.get("id"))
        if data is None:
            _skip(report, item["name"], "the file could not be read from the chat")
            continue
        if len(data) > MAX_ARTIFACT_BYTES:
            _skip(report, item["name"], "the file is larger than 10 MB")
            continue
        try:
            await backend.write_file(ref, f"{OUTPUTS_DIR}/{name}", data)
        except (PathNotAllowed, FileTooLarge):
            _skip(report, item["name"], "the file could not be placed in the sandbox")
            continue
        report.restored.append(name)
        total += max(size, len(data))


def _problem(name: str, size, restored_count: int, total: int) -> str | None:
    if name in ("", ".", "..") or len(name.encode()) > MAX_FILE_NAME_BYTES:
        return "the file name cannot be used in the sandbox"
    if not isinstance(size, int) or size <= 0:
        return "the file is empty"
    if size > MAX_ARTIFACT_BYTES:
        return "the file is larger than 10 MB"
    if restored_count >= MAX_RESTORED_FILES:
        return f"only {MAX_RESTORED_FILES} files are restored"
    if total + size > MAX_RESTORED_TOTAL_BYTES:
        return "the restored files would pass 100 MB in total"
    return None


def _skip(report: RestoreReport, name: str, reason: str) -> None:
    report.skipped.append((artifact_name(name), reason))


async def _download(client: httpx.AsyncClient, user: User, artifact_id) -> bytes | None:
    try:
        response = await _get(client, user, f"/assist/chat-artifacts/{UUID(str(artifact_id))}")
    except ValueError:
        return None
    if response.status_code >= 400:
        return None
    data = _payload(response)
    return _decode_data_url(data.get("blobPath") if isinstance(data, dict) else None)


def _decode_data_url(blob_path) -> bytes | None:
    header, comma, payload = blob_path.partition(",") if isinstance(blob_path, str) else ("", "", "")
    if not comma or not header.startswith("data:") or not header.endswith(";base64"):
        return None
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return None


async def _get(client: httpx.AsyncClient, user: User, path: str) -> httpx.Response:
    try:
        response = await client.get(
            f"{workspace_api_url()}{path}", headers={"Authorization": f"Bearer {user.access_token}"}
        )
    except httpx.HTTPError as error:
        raise _ChatFilesUnreachable from error
    if response.status_code >= 500 or response.status_code in (401, 403):
        raise _ChatFilesUnreachable
    return response


def _payload(response: httpx.Response):
    try:
        return response.json().get("data")
    except (ValueError, AttributeError):
        return None


def _items(response: httpx.Response) -> list[dict]:
    data = _payload(response)
    if response.status_code >= 400 or not isinstance(data, list):
        raise _ChatFilesUnreachable
    return [item for item in data if isinstance(item, dict)]
