from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from uuid import UUID

import httpx

from app.core.config import settings, workspace_api_url
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.tools.sandbox.audit_upload_ee import workspace_auth_headers
from app.features.langgraph.tools.sandbox.backend_ee import (
    ProducedFile,
    SandboxBackend,
    SandboxError,
    SandboxRef,
)

MAX_ARTIFACT_BYTES = 10 * 1024 * 1024
OUTPUTS_DIR = "outputs"
UNSAFE_NAME_CHARACTERS = re.compile(r'[\\/:*?"<>|#\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]')

CONTENT_TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".jsx": "text/jsx",
    ".ts": "text/typescript",
    ".tsx": "text/tsx",
    ".json": "application/json",
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".svg": "image/svg+xml",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".xml": "application/xml",
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


@dataclass(frozen=True)
class FileOutcome:
    name: str
    saved: bool
    reason: str = ""


def artifact_name(relative_path: str) -> str:
    return UNSAFE_NAME_CHARACTERS.sub("_", relative_path)[:255]


def content_type_of(name: str) -> str | None:
    dot = name.rfind(".")
    return CONTENT_TYPES.get(name[dot:].lower()) if dot >= 0 else None


async def save_produced_files(
    backend: SandboxBackend,
    ref: SandboxRef,
    files: list[ProducedFile],
    *,
    user: User,
    conversation_id: str | None,
) -> list[FileOutcome]:
    outcomes: list[FileOutcome] = []
    for produced in files:
        outcomes.append(await _save_one(backend, ref, produced, user, conversation_id))
    return outcomes


async def _save_one(
    backend: SandboxBackend,
    ref: SandboxRef,
    produced: ProducedFile,
    user: User,
    conversation_id: str | None,
) -> FileOutcome:
    name = artifact_name(produced.name)
    content_type = content_type_of(name)
    if content_type is None:
        return FileOutcome(name, False, "this file type cannot be shown in the chat")
    if produced.size_bytes <= 0:
        return FileOutcome(name, False, "the file is empty")
    if produced.size_bytes > MAX_ARTIFACT_BYTES:
        return FileOutcome(name, False, "the file is larger than 10 MB")
    try:
        conversation_guid = str(UUID(conversation_id or ""))
    except ValueError:
        return FileOutcome(name, False, "this conversation cannot keep files")

    try:
        data = await backend.read_file(ref, f"{OUTPUTS_DIR}/{produced.name}", MAX_ARTIFACT_BYTES)
    except SandboxError:
        return FileOutcome(name, False, "the file could not be read from the sandbox")

    body = {
        "conversationId": conversation_guid,
        "name": name,
        "contentType": content_type,
        "sizeBytes": len(data),
        "blobPath": f"data:{content_type};base64,{base64.b64encode(data).decode('ascii')}",
        "sourceArtifact": None,
        "origin": "Generated",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0), verify=settings.SSL_VERIFY) as client:
            response = await client.post(
                f"{workspace_api_url()}/assist/chat-artifacts",
                json=body,
                headers=workspace_auth_headers(user),
            )
    except httpx.HTTPError:
        logger.warning("sandbox artifact upload failed to connect", extra={"artifact": name})
        return FileOutcome(name, False, "the file could not be saved to the chat")
    if response.status_code >= 400:
        logger.warning("sandbox artifact upload rejected", extra={"artifact": name, "status": response.status_code})
        return FileOutcome(name, False, "the file could not be saved to the chat")
    return FileOutcome(name, True)
