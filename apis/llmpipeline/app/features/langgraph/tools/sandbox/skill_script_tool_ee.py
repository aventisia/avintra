from __future__ import annotations

import asyncio
import json
import posixpath
from collections.abc import Collection, Sequence

from langchain_core.tools import tool

from app.features.auth.authenticated_user import User
from app.features.langgraph.skills.skill_loader import (
    normalize_skill_configs,
    runnable_skill_files,
    skill_files,
    skill_matches_env,
    skill_sandbox_folder,
)
from app.features.langgraph.tools.sandbox.attachment_staging_ee import Attachment
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import (
    DEFAULT_TIMEOUT_S,
    MAX_TIMEOUT_S,
    run_python_call,
    home_chat_sandbox_offered,
)
from app.features.langgraph.tools.sandbox.skill_staging_ee import unpack_code, zip_files
from app.features.llm_providers.llm_providers_schemas import LLMRequest

RUN_SKILL_SCRIPT_TOOL_NAME = "run_skill_script"
AUDIT_MARKER = "# AVINTRA-SKILL-RUN"
MAX_SKILL_FILES = 100


@tool
async def run_skill_script(
    skill_name: str,
    file_name: str,
    inputs: dict | None = None,
    arguments: list[str] | None = None,
) -> dict:
    """
    Run a Python script that a skill ships, in a private, isolated sandbox.

    Use it only for a script listed as runnable for a skill in this request. The platform copies
    the saved script from the skill into the sandbox before running it, so never pass its code.
    Files written to /workspace/outputs/ are attached to the chat (png, jpg, svg, csv, json, txt,
    html, pdf, xlsx, docx, pptx; up to 10 MB each). The script receives the inputs as a JSON
    string in its first argument, followed by any arguments, which it reads like ordinary
    command-line arguments (sys.argv). Passing arguments without inputs leaves the JSON string out,
    so for a script that reads only command-line options pass arguments, [] for none. The skill's
    other text files are copied beside it at the same relative paths. Files the user attached to the
    chat are in /workspace/inputs/ under their own names as the original files. It has the same packages,
    limits and closed network as run_python.

    Args:
        skill_name: Exact name of the skill that ships the script.
        file_name: Exact file name, with its folder, of the runnable script.
        inputs: Optional JSON object the script reads from its first argument.
        arguments: Optional command-line arguments passed to the script in order.

    Returns:
        Exit code, stdout, stderr, and the files saved to the chat.
    """

    # IMPORTANT NOTE: the call is executed by ToolExecutor, which has the signed-in user, the conversation and the skills this turn loaded.
    return {
        "status": "requires_backend_execution",
        "message": "Tool call will be executed by the backend sandbox.",
    }


async def run_skill_script_call(
    request: LLMRequest | None,
    user: User | None,
    args: dict,
    skills: list | None,
    backend=None,
    attachments: Sequence[Attachment] = (),
    *,
    script_skill_names: Collection[str],
) -> tuple[str, bool]:
    if not home_chat_sandbox_offered(request) or not isinstance(user, User):
        return "The code sandbox is not available for this conversation.", True

    wanted_skill = str(args.get("skill_name") or "").strip()
    wanted_file = str(args.get("file_name") or "").strip()
    if not wanted_skill or not wanted_file:
        return "Choose a runnable skill script by skill_name and file_name.", True

    selected = normalize_skill_configs(skills)
    skill = next(
        (item for item in selected if item.name.casefold() == wanted_skill.casefold()),
        None,
    )
    if skill is None:
        return "That skill is not available for this turn.", True

    if not skill_matches_env(skill, getattr(user, "env_type", None)):
        return "That skill is not available for this turn.", True

    if skill.name.casefold() not in {name.casefold() for name in script_skill_names}:
        return "That skill is not available for this turn.", True

    script = next(
        (
            file_info
            for file_info in runnable_skill_files(skill)
            if str(file_info.get("file_name") or "").casefold() == wanted_file.casefold()
        ),
        None,
    )
    if script is None:
        return "That file is not a runnable script of the selected skill.", True

    name = _safe_path(script.get("file_name"))
    if name is None or not _is_python(script):
        return "That skill script cannot be run.", True

    folder = skill_sandbox_folder(skill)
    files = _sandbox_files(skill)
    if len(files) > MAX_SKILL_FILES:
        return f"That skill has more than {MAX_SKILL_FILES} files, too many to run its script.", True

    inputs = args.get("inputs")
    if not isinstance(inputs, dict):
        inputs = {}
    arguments = args.get("arguments")
    script_path = f"{folder}/{name}"
    script_dir = posixpath.dirname(script_path)
    argv = [script_path]
    if inputs or not isinstance(arguments, list):
        argv.append(json.dumps(inputs))
    if isinstance(arguments, list):
        argv.extend(str(item) for item in arguments)
    audit = json.dumps(
        {"skill": skill.name, "script": name}, ensure_ascii=False
    )
    archive_path = f"{folder}.zip"
    code = (
        f"{AUDIT_MARKER} {audit}\n"
        f"{unpack_code(archive_path)}"
        "import runpy, sys\n"
        f"sys.path[:0] = [{script_dir!r}, {folder!r}]\n"
        f"sys.argv = {argv!r}\n"
        f"runpy.run_path({script_path!r}, run_name='__main__')\n"
    )
    timeout_s = _saved_timeout(script)
    return await run_python_call(
        request,
        user,
        {"code": code, "timeout_seconds": timeout_s},
        backend,
        attachments=attachments,
        files={archive_path: await asyncio.to_thread(zip_files, files)},
        own_process=True,
    )


def skill_files_for_run_python(
    skills: list | None, user: User | None, script_skill_names: Collection[str]
) -> dict[str, bytes]:
    allowed = {name.casefold() for name in script_skill_names}
    files: dict[str, bytes] = {}
    for skill in normalize_skill_configs(skills):
        if (
            skill.name.casefold() in allowed
            and skill_matches_env(skill, getattr(user, "env_type", None))
            and runnable_skill_files(skill)
        ):
            files.update(_sandbox_files(skill))
    return files


def _sandbox_files(skill) -> dict[str, bytes]:
    folder = skill_sandbox_folder(skill)
    files: dict[str, bytes] = {}
    for file_info in skill_files(skill):
        file_name = _safe_path(file_info.get("file_name"))
        content = file_info.get("content")
        if file_name is not None and content is not None:
            files[f"{folder}/{file_name}"] = str(content).encode("utf-8")
    return files


def _safe_path(value) -> str | None:
    path = str(value or "")
    if not path or "\\" in path or "\0" in path or path.startswith("/"):
        return None
    if any(part in ("", ".", "..") for part in path.split("/")):
        return None
    return path


def _is_python(file_info: dict) -> bool:
    name = str(file_info.get("file_name") or "")
    return name.lower().endswith(".py") or str(
        file_info.get("file_type") or ""
    ).casefold() == "python"


def _saved_timeout(file_info: dict) -> int:
    value = file_info.get("runnable_timeout_seconds")
    if isinstance(value, bool) or not isinstance(value, int):
        return DEFAULT_TIMEOUT_S
    return max(1, min(value, MAX_TIMEOUT_S))
