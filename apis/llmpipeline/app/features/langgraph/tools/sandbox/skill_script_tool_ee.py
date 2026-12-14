from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Collection, Sequence

from langchain_core.tools import tool

from app.features.auth.authenticated_user import User
from app.features.langgraph.skills.skill_loader import (
    normalize_skill_configs,
    runnable_skill_files,
    skill_files,
    skill_matches_env,
)
from app.features.langgraph.tools.sandbox.attachment_staging_ee import Attachment
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import (
    DEFAULT_TIMEOUT_S,
    MAX_TIMEOUT_S,
    run_python_call,
    sandbox_offered,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest

RUN_SKILL_SCRIPT_TOOL_NAME = "run_skill_script"
SKILLS_DIR = "skills"
AUDIT_MARKER = "# AVINTRA-SKILL-RUN"


@tool
async def run_skill_script(skill_name: str, file_name: str, inputs: dict | None = None) -> dict:
    """
    Run a Python script that a skill ships, in a private, isolated sandbox.

    Use it only for a script listed as runnable for a skill in this request. The platform copies
    the saved script from the skill into the sandbox before running it, so never pass its code.
    Files written to /workspace/outputs/ are attached to the chat (png, jpg, svg, csv, json, txt,
    html, pdf, xlsx, docx, pptx; up to 10 MB each). The script receives the inputs as a JSON
    string in its first argument. It has the same packages, limits and closed network as
    run_python.

    Args:
        skill_name: Exact name of the skill that ships the script.
        file_name: Exact file name of the runnable script.
        inputs: Optional JSON object the script reads from its first argument.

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
    if not sandbox_offered(request) or not isinstance(user, User):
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

    name = _safe_name(script.get("file_name"))
    if name is None or not _is_python(script):
        return "That skill script cannot be run.", True

    folder = _skill_folder(skill)
    files: dict[str, bytes] = {}
    for file_info in skill_files(skill):
        file_name = _safe_name(file_info.get("file_name"))
        content = file_info.get("content")
        if file_name is not None and content is not None and _is_python(file_info):
            files[f"{folder}/{file_name}"] = str(content).encode("utf-8")

    inputs = args.get("inputs")
    if not isinstance(inputs, dict):
        inputs = {}
    script_path = f"{folder}/{name}"
    audit = json.dumps(
        {"skill": skill.name, "script": name}, ensure_ascii=False
    )
    code = (
        f"{AUDIT_MARKER} {audit}\n"
        "import runpy, sys\n"
        f"sys.path.insert(0, {folder!r})\n"
        f"sys.argv = [{script_path!r}, {json.dumps(inputs)!r}]\n"
        f"runpy.run_path({script_path!r}, run_name='__main__')\n"
    )
    timeout_s = _saved_timeout(script)
    return await run_python_call(
        request,
        user,
        {"code": code, "timeout_seconds": timeout_s},
        backend,
        attachments=attachments,
        files=files,
    )


def _safe_name(value) -> str | None:
    name = str(value or "")
    if (
        not name
        or "\\" in name
        or ".." in name.split("/")
        or name != posixpath.basename(name)
    ):
        return None
    return name


def _is_python(file_info: dict) -> bool:
    name = str(file_info.get("file_name") or "")
    return name.lower().endswith(".py") or str(
        file_info.get("file_type") or ""
    ).casefold() == "python"


def _skill_folder(skill) -> str:
    skill_id = str(skill.metadata.get("skill_id") or "")
    folder = re.sub(r"[^A-Za-z0-9_-]", "_", skill_id or skill.name)[:64]
    return f"{SKILLS_DIR}/{folder or 'skill'}"


def _saved_timeout(file_info: dict) -> int:
    value = file_info.get("runnable_timeout_seconds")
    if isinstance(value, bool) or not isinstance(value, int):
        return DEFAULT_TIMEOUT_S
    return max(1, min(value, MAX_TIMEOUT_S))
