from __future__ import annotations

import hashlib
import posixpath
import re
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass

from app.core.logger import logger
from app.features.langgraph.tools.sandbox.artifact_upload_ee import artifact_name
from app.features.langgraph.tools.sandbox.backend_ee import (
    SandboxBackend,
    SandboxError,
    SandboxGone,
    SandboxRef,
    SandboxUnavailable,
)
from app.features.langgraph.tools.sandbox.workspace_memory_ee import remember

INPUTS_DIR = "inputs"
ATTACHMENT_BLOCK = re.compile(r'<attachment name="([^"]*)">\n([\s\S]*?)\n</attachment>')
ATTACHMENT_CLOSER = "\n</attachment>"
UNSAFE_NAME_CHARACTERS = re.compile(r"[^\w.\- ]")
EXTRACTED_SUFFIXES = (".docx", ".xlsx", ".xls", ".ods")
MAX_STAGED_FILES = 20
MAX_NAME_BYTES = 100
MAX_SUFFIX_BYTES = 20
REMEMBERED_SESSIONS = 512

_staged: OrderedDict[str, set[str]] = OrderedDict()


@dataclass(frozen=True)
class Attachment:
    name: str
    text: str


def attachments_in(messages: Iterable) -> list[Attachment]:
    found: list[Attachment] = []
    for message in messages:
        if getattr(message, "type", None) != "human":
            continue
        text = _text_of(getattr(message, "content", ""))
        # IMPORTANT NOTE: the lazy block pattern rescans to the end of the text for every opener
        # without a closer, which is quadratic; cutting the text after its last closer keeps it linear.
        text = text[: text.rfind(ATTACHMENT_CLOSER) + len(ATTACHMENT_CLOSER)] if ATTACHMENT_CLOSER in text else ""
        for block in ATTACHMENT_BLOCK.finditer(text):
            found.append(Attachment(_unescape(block.group(1)), block.group(2)))
    return found


async def stage_attachments(
    backend: SandboxBackend,
    ref: SandboxRef,
    attachments: Iterable[Attachment],
    originals: frozenset[str] = frozenset(),
) -> list[str]:
    files = _plan(attachments, originals)
    if not files:
        return []
    done = remember(_staged, ref.workspace_id, set(), REMEMBERED_SESSIONS)
    for file_name, text in files.items():
        marker = hashlib.sha256(f"{file_name}\0{text}".encode()).hexdigest()[:16]
        if marker in done:
            continue
        try:
            await backend.write_file(ref, f"{INPUTS_DIR}/{file_name}", text.encode("utf-8"))
        except (SandboxGone, SandboxUnavailable):
            logger.warning("could not copy attachments into the sandbox")
            return []
        except SandboxError:
            logger.warning("could not copy an attachment into the sandbox")
            continue
        done.add(marker)
    return list(files)


def _plan(attachments: Iterable[Attachment], originals: frozenset[str] = frozenset()) -> dict[str, str]:
    files: dict[str, str] = {}
    for attachment in reversed(list(attachments)):
        if artifact_name(re.split(r"[\\/]", attachment.name)[-1]) in originals:
            continue
        file_name = _file_name(attachment.name)
        if files.get(file_name, attachment.text) != attachment.text:
            stem, suffix = posixpath.splitext(file_name)
            file_name = f"{stem}-{hashlib.sha256(attachment.text.encode()).hexdigest()[:8]}{suffix}"
        files[file_name] = attachment.text
        if len(files) == MAX_STAGED_FILES:
            break
    return files


def _file_name(raw: str) -> str:
    base = re.split(r"[\\/]", raw)[-1]
    cleaned = UNSAFE_NAME_CHARACTERS.sub("_", base).strip(" .")
    stem, suffix = posixpath.splitext(cleaned)
    if len(suffix.encode()) > MAX_SUFFIX_BYTES:
        stem, suffix = cleaned, ""
    stem = stem.encode()[: MAX_NAME_BYTES - len(suffix.encode())].decode(errors="ignore").strip(" .")
    cleaned = (stem or "attachment") + suffix
    return cleaned + ".txt" if cleaned.lower().endswith(EXTRACTED_SUFFIXES) else cleaned


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        part if isinstance(part, str) else str(part.get("text") or "")
        for part in content
        if isinstance(part, (str, dict))
    )


def _unescape(name: str) -> str:
    return name.replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
