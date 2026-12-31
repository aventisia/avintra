from app.core.config import is_community_deployment, settings
from app.features.langgraph.tools.translator.translator import translate_text
from app.features.langgraph.tools.m365 import M365_TOOLS
from app.features.langgraph.tools.outlook.outlook_tools import outlook_send_email
from app.features.langgraph.tools.queues import QUEUE_TOOLS
from app.features.langgraph.tools.sandbox.automation_ee import save_automation
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import run_python
from app.features.langgraph.tools.sandbox.skill_script_tool_ee import run_skill_script
from app.features.langgraph.tools.voice.voice_tools import end_call, hold_call
from app.features.langgraph.tools.workspace.workspace_tools import workspace_navigate
from app.features.langgraph.tools.voice_handover_tool import delegate_to_manager


# IMPORTANT NOTE: keep these in sync with BuiltInActionNames in
# apis/WorcBackend-legacy/WorkspaceAPIs/Features/Tools/Helpers/ToolOperationHelpers.cs.
BUILTIN_TOOL_NAMES = frozenset(
    {
        "translate_text",
        "outlook_send_email",
        "workspace_navigate",
        "end_call",
        "hold_call",
        "delegate_to_manager",
        "run_python",
        "run_skill_script",
        "save_automation",
        *(tool.name for tool in QUEUE_TOOLS),
        *(tool.name for tool in M365_TOOLS),
    }
)
_BUILTIN_TOOL_NAMES_CASEFOLD = frozenset(name.casefold() for name in BUILTIN_TOOL_NAMES)


def is_builtin_tool_name(name: str | None) -> bool:
    """Return whether ``name`` is reserved for a built-in tool, ignoring case."""

    return bool(name) and name.casefold() in _BUILTIN_TOOL_NAMES_CASEFOLD


def load_platform_tools(
    registry,
):
    """
    Register built-in and integration LangGraph tools.

    This method is executed during application startup to populate the
    ToolRegistry with platform tools and optional third-party
    integrations.

    Registered tools:
        - translate_text: Text translation.

        - outlook_send_email: Outlook mail integration.

        - avintra_queues_*: Built-in Queue Management actions on the agent's queues.

        - avintra_m365_*: Application-access Outlook and SharePoint actions on the agent's mailboxes and sites.

        - workspace_navigate: Shows a button that opens a Workspace page.

        - end_call: Ends a voice call after the agent says goodbye (offered to every voice agent).

        - hold_call: Holds a voice call until the caller speaks or a timer expires (offered to every voice agent).

        - run_python: Runs Python in the Commercial chat code sandbox (offered per request).

        - save_automation: Saves a script and its read-only sources so the user can run it again.

        - run_skill_script: Runs a runnable skill script in the same sandbox (offered per request).

        - delegate_to_manager: Hands the call to another agent (Agent2Agent handover).

    Args:
        registry:
            ToolRegistry instance responsible for storing and retrieving
            available tools.

    Returns:
        None
    """

    registry.register_many(
        [
            translate_text,
            outlook_send_email,
            workspace_navigate,
            end_call,
            delegate_to_manager,
            *QUEUE_TOOLS,
            *M365_TOOLS,
            hold_call,
        ]
    )

    if settings.SANDBOX_ENABLED and not is_community_deployment():
        registry.register(run_python)
        registry.register(run_skill_script)
        registry.register(save_automation)
