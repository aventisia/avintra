from __future__ import annotations

import asyncio
import hashlib
import io
import zipfile
from collections import OrderedDict

from app.core.logger import logger
from app.features.langgraph.tools.sandbox.backend_ee import (
    SandboxBackend,
    SandboxError,
    SandboxLimitReached,
    SandboxRef,
)
from app.features.langgraph.tools.sandbox.workspace_memory_ee import remember

SKILLS_ARCHIVE = "skills.zip"
UNPACK_TIMEOUT_S = 30
REMEMBERED_SESSIONS = 512

_staged: OrderedDict[str, set[str]] = OrderedDict()


def zip_files(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, data in files.items():
            archive.writestr(path, data)
    return buffer.getvalue()


def unpack_code(archive_path: str) -> str:
    return f"import zipfile\nzipfile.ZipFile({archive_path!r}).extractall()\n"


async def stage_skill_files(backend: SandboxBackend, ref: SandboxRef, files: dict[str, bytes]) -> None:
    digest = hashlib.sha256(repr(sorted(files.items())).encode()).hexdigest()
    done = remember(_staged, ref.workspace_id, set(), REMEMBERED_SESSIONS)
    if digest in done:
        return
    try:
        await backend.write_file(ref, SKILLS_ARCHIVE, await asyncio.to_thread(zip_files, files))
        unpacked = await backend.exec(ref, unpack_code(SKILLS_ARCHIVE), UNPACK_TIMEOUT_S)
    except SandboxLimitReached:
        raise
    except SandboxError:
        logger.warning("could not copy the skill files into the sandbox")
        return
    if unpacked.exit_code != 0:
        logger.warning("could not unpack the skill files in the sandbox")
        return
    done.add(digest)
