from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence

from langchain_core.tools import tool

from app.core.config import is_community_deployment, settings
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.providers.anthropic_provider import HOME_CHAT_ACTION
from app.features.langgraph.tools.sandbox.artifact_restore_ee import MAX_REPORTED_SKIPPED, RestoreReport, restore_chat_files
from app.features.langgraph.tools.sandbox.artifact_upload_ee import save_produced_files
from app.features.langgraph.tools.sandbox.audit_upload_ee import queue_run_audit
from app.features.langgraph.tools.sandbox.attachment_staging_ee import INPUTS_DIR, Attachment, stage_attachments
from app.features.langgraph.tools.sandbox.backend_ee import (
    CodeTooLarge,
    ExecResult,
    SandboxBackend,
    SandboxError,
    SandboxGone,
    SandboxLimitReached,
    SandboxQuotaReached,
    SandboxSpec,
    SandboxUnavailable,
    SandboxUserBusy,
)
from app.features.langgraph.tools.sandbox.remote_docker_backend_ee import RemoteDockerBackend
from app.features.langgraph.tools.sandbox.sandbox_claim_ee import chat_run
from app.features.langgraph.tools.sandbox.skill_staging_ee import stage_skill_files
from app.features.llm_providers.llm_providers_schemas import LLMRequest

RUN_PYTHON_TOOL_NAME = "run_python"
DEFAULT_TIMEOUT_S = 60
MAX_TIMEOUT_S = 120
MAX_STREAM_CHARS = 16_000
LARGE_RESULT_CHARS = 20_000
PREVIEW_CHARS = 600
PROCESS_LIMIT_MARKER = re.compile(r"BlockingIOError|Resource temporarily unavailable|can't start new thread")
PREVIOUS_END_NOTES = {
    "switched": "The files from your earlier runs in this chat were cleared when the user used the sandbox in another of their chats.",
    "reaped": "Your earlier sandbox for this chat was removed after a period of time.",
    "evicted": "Your earlier sandbox for this chat was removed to make room for other people.",
}
DEFAULT_PREVIOUS_END_NOTE = "Your earlier sandbox for this chat stopped working and was replaced."

_backend: SandboxBackend | None = None


@tool
async def run_python(code: str, timeout_seconds: int = DEFAULT_TIMEOUT_S) -> dict:
    """
    Run Python 3.12 code in a private, isolated sandbox and return its output.

    Use it for calculations, data analysis, charts and building files. Each call starts a
    fresh process, so keep state in files rather than variables. Files written to
    /workspace/outputs/ are attached to the chat (png, jpg, svg, csv, json, txt, html, pdf,
    xlsx, docx, pptx; up to 10 MB each). Files the user attached to the chat are in
    /workspace/inputs/ under their own names as the original files (a real .xlsx, .docx, .pdf or image),
    so open them there instead of pasting their content into the code. When an original could not be
    saved, a text, Word or spreadsheet file arrives as its extracted text instead (named like
    report.xlsx.txt); the run result says which. Installed: pandas, numpy, scipy, scikit-learn, statsmodels,
    matplotlib, seaborn, openpyxl, xlsxwriter, python-docx, python-pptx, pypdf, reportlab, pillow,
    beautifulsoup4, lxml, defusedxml. The network is closed except PyPI: pip install works only when this server
    allows it, and nothing else can be downloaded. Work in /workspace (or /tmp). The sandbox is removed after
    a few minutes idle and when the user uses it in another of their chats. Then the files you saved to
    /workspace/outputs/ in this chat (allowed file types, up to 10 MB each) are copied back under their own names
    before your next run, and the run result says which; other working files and installed packages are lost. Print what you
    want to see: stdout and stderr come back, truncated when long, and a run that prints more than
    about 64 KB is stopped, so summarise or write to a file.

    Args:
        code: The complete Python program to run.
        timeout_seconds: Wall-clock limit for this run, 1 to 120 seconds.

    Returns:
        Exit code, stdout, stderr, and the files saved to the chat.
    """

    # IMPORTANT NOTE: the call is executed by ToolExecutor, which has the signed-in user and the conversation.
    return {
        "status": "requires_backend_execution",
        "message": "Tool call will be executed by the backend sandbox.",
    }


def sandbox_offered(request: LLMRequest | None) -> bool:
    return bool(
        settings.SANDBOX_ENABLED
        and not is_community_deployment()
        and request is not None
        and request.action == HOME_CHAT_ACTION
        and not request.is_temp_chat
        and not request.is_chat_agent
        and not request.is_voice_agent
        and request.channel == "chat"
        and request.conversation_id
    )


def get_backend() -> SandboxBackend:
    global _backend
    if _backend is None:
        _backend = RemoteDockerBackend(settings.SANDBOX_API_URL, settings.SANDBOX_API_TOKEN)
    return _backend


def set_backend(backend: SandboxBackend | None) -> None:
    global _backend
    _backend = backend


async def run_python_call(
    request: LLMRequest | None,
    user: User | None,
    args: dict,
    backend: SandboxBackend | None = None,
    attachments: Sequence[Attachment] = (),
    files: dict[str, bytes] | None = None,
    skill_files: dict[str, bytes] | None = None,
) -> tuple[str, bool]:
    # IMPORTANT NOTE: re-checked here, not only when the tool is offered, so a model that names the tool
    # on a request that was never offered it (voice, agents, Community) still gets nothing.
    if not sandbox_offered(request) or not isinstance(user, User):
        return "The code sandbox is not available for this conversation.", True

    code = args.get("code")
    if not isinstance(code, str) or not code.strip():
        return "No code was given. Send the Python program in the code argument.", True
    timeout_s = _clamp_timeout(args.get("timeout_seconds"))
    backend = backend or get_backend()

    try:
        with chat_run(user):
            spec = SandboxSpec(str(user.tenant_id), str(user.user_id), request.conversation_id)
            ref = await backend.create(spec)
            restore = await restore_chat_files(backend, ref, user, request.conversation_id)
            if files:
                try:
                    for path, data in files.items():
                        await backend.write_file(ref, path, data)
                except SandboxError:
                    logger.warning("could not copy a skill script into the sandbox")
                    return "The skill's script could not be copied into the sandbox.", True
            if skill_files:
                await stage_skill_files(backend, ref, skill_files)
            text_copies = await stage_attachments(backend, ref, attachments, restore.originals)
            result = await backend.exec(ref, code, timeout_s)
            queue_run_audit(result.audit_entry, user=user)
            outcomes = []
            if result.files:
                outcomes = await save_produced_files(
                    backend, ref, result.files, user=user, conversation_id=request.conversation_id
                )
    except SandboxUserBusy as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        return (
            "The code sandbox is busy running other code for this user, and each user can "
            "run one at a time. Tell the user to try again once that run finishes, and carry on without running code.",
            True,
        )
    except SandboxQuotaReached as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        return f"{exc} Tell the user, and carry on without running code.", True
    except SandboxLimitReached as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        return (
            "The code sandbox on this server is busy. "
            "Tell the user it is busy and to try again shortly, and carry on without running code.",
            True,
        )
    except CodeTooLarge as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        return "The program is too large to run. Send a shorter one.", True
    except SandboxGone as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        return (
            "The sandbox was reset, or taken over by another of the user's chats, while the code was starting. "
            "Run the code again once; if it fails again, tell the user and carry on without it.",
            True,
        )
    except SandboxUnavailable as exc:
        queue_run_audit(getattr(exc, "audit_entry", None), user=user)
        logger.warning("code sandbox unavailable")
        return (
            "The code sandbox is not available right now. "
            "Tell the user and carry on without running code.",
            True,
        )
    return _describe(result, outcomes, ref.previous_end, restore, text_copies), False


def _clamp_timeout(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return DEFAULT_TIMEOUT_S
    return max(1, min(value, MAX_TIMEOUT_S))


def _clip(text: str, truncated: bool) -> str:
    if len(text) <= MAX_STREAM_CHARS and not truncated:
        return text
    return text[:MAX_STREAM_CHARS] + "\n[output truncated]"


def _describe(
    result: ExecResult,
    outcomes,
    previous_end: str | None = None,
    restore: RestoreReport | None = None,
    text_copies: Sequence[str] = (),
) -> str:
    report = {
        "exit_code": result.exit_code,
        "stdout": _clip(result.stdout, result.stdout_truncated),
        "stderr": _clip(result.stderr, result.stderr_truncated),
        "duration_ms": result.duration_ms,
        "files_saved_to_chat": [item.name for item in outcomes if item.saved],
    }
    dropped = [{"name": item.name, "reason": item.reason} for item in outcomes if not item.saved]
    if dropped:
        report["files_not_saved"] = dropped
    notes = []
    if previous_end:
        kept = " except the chat files restored below" if restore and restore.restored else ""
        notes.append(
            f"{PREVIOUS_END_NOTES.get(previous_end, DEFAULT_PREVIOUS_END_NOTE)} This run started in a new "
            f"workspace, so working files from earlier runs are gone{kept}."
        )
    notes.extend(_restore_notes(restore))
    if text_copies:
        notes.append(
            "These attached files have only a text copy in /workspace/inputs/, because the original could not be used: "
            f"{', '.join(text_copies)}."
        )
    if result.timed_out:
        notes.append("The run hit its time limit and was stopped.")
    if result.oom_killed:
        notes.append("The run used more memory than allowed and was stopped.")
    if result.output_limit_hit:
        notes.append(
            "The run printed more than the output limit and was stopped. Print less: summarise, "
            "or write the data to a file in /workspace/outputs/."
        )
    if PROCESS_LIMIT_MARKER.search(result.stderr):
        notes.append("The run hit the limit on processes or threads it may start.")
    if result.workspace_reset:
        notes.append("The sandbox was reset, so earlier files in it are gone.")
    if notes:
        report["notes"] = notes
    return json.dumps(report)


def _restore_notes(restore: RestoreReport | None) -> list[str]:
    if restore is None:
        return []
    notes = []
    if restore.restored:
        notes.append(
            "Files from this chat were restored into /workspace/outputs/ under their own names: "
            f"{', '.join(restore.restored)}. Open and change them there; a file you change is saved as a new version, "
            "and one you leave alone is not saved again."
        )
    if restore.placed_originals:
        notes.append(
            "Files the user attached were placed in /workspace/inputs/ as the original files under their own names: "
            f"{', '.join(restore.placed_originals)}."
        )
    if restore.skipped:
        shown = restore.skipped[:MAX_REPORTED_SKIPPED]
        listed = "; ".join(f"{name} ({reason})" for name, reason in shown)
        more = len(restore.skipped) - len(shown)
        notes.append(
            f"These earlier chat files were not restored: {listed}{f'; and {more} more' if more > 0 else ''}."
        )
    if restore.unreachable:
        notes.append(
            "Earlier chat files could not be restored right now (the chat's files could not be read or copied). "
            "Files you made in earlier runs may be missing; recreate what you need or tell the user."
        )
    return notes


async def save_connector_result(
    request: LLMRequest | None,
    user: User | None,
    tool_name: str,
    content: str,
    backend: SandboxBackend | None = None,
) -> str | None:
    if len(content) <= LARGE_RESULT_CHARS or not sandbox_offered(request) or not isinstance(user, User):
        return None
    name = f"{re.sub(r'[^A-Za-z0-9_-]', '_', tool_name)[:60]}-{hashlib.sha256(content.encode()).hexdigest()[:8]}.json"
    path = f"{INPUTS_DIR}/{name}"
    try:
        backend = backend or get_backend()
        with chat_run(user):
            ref = await backend.create(SandboxSpec(str(user.tenant_id), str(user.user_id), request.conversation_id))
            await backend.write_file(ref, path, content.encode("utf-8"))
    except SandboxUserBusy:
        return (
            f"The result is large ({len(content)} characters) and the code sandbox is busy, so it was not saved. "
            f"If this was a read, read it again once the sandbox is free; do not repeat a write. Start of the result: {content[:PREVIEW_CHARS]}"
        )
    except SandboxError:
        logger.warning("could not save a connector result in the sandbox")
        return None
    return (
        f"The result is large ({len(content)} characters), so it was saved as /workspace/{path} in the code sandbox. "
        f"Read it with run_python instead of asking for it again. Start of the result: {content[:PREVIEW_CHARS]}"
    )
