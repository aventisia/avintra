from app.core.config import is_community_deployment, settings
from app.features.langgraph.tools.translator.translator import translate_text
from app.features.langgraph.tools.gmail.gmail_tools import gmail_search_emails, gmail_send_email
from app.features.langgraph.tools.github.github_tools import github_create_issue, github_list_issues
from app.features.langgraph.tools.slack.slack_tools import slack_list_channels, slack_send_message
from app.features.langgraph.tools.calendar.calendar_tools import calendar_create_event, calendar_list_events
from app.features.langgraph.tools.outlook.outlook_tools import outlook_send_email
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import run_python
from app.features.langgraph.tools.sandbox.skill_script_tool_ee import run_skill_script
from app.features.langgraph.tools.voice.voice_tools import end_call
from app.features.langgraph.tools.workspace.workspace_tools import workspace_navigate
from app.features.langgraph.tools.voice_handover_tool import delegate_to_manager


def load_platform_tools(
    registry,
):
    """
    Register built-in and integration LangGraph tools.

    This method is executed during application startup to populate the
    ToolRegistry with platform tools and optional third-party
    integrations.

    Registered tools:
        - calculator, current_time, summarize_text, translate_text,
          analyze_text: Built-in utility tools.

        - gmail_send_email, gmail_search_emails: Gmail integration.

        - github_list_issues, github_create_issue: GitHub integration.

        - slack_send_message, slack_list_channels: Slack integration.

        - calendar_create_event, calendar_list_events: Calendar integration.

        - workspace_navigate: Shows a button that opens a Workspace page.

        - end_call: Ends a voice call after the agent says goodbye (offered to every voice agent).

        - run_python: Runs Python in the Commercial chat code sandbox (offered per request).

        - run_skill_script: Runs a runnable skill script in the same sandbox (offered per request).

        - delegate_to_manager: Hands the call to the configured manager agent.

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
            gmail_send_email,
            gmail_search_emails,
            github_list_issues,
            github_create_issue,
            slack_send_message,
            slack_list_channels,
            calendar_create_event,
            calendar_list_events,
            outlook_send_email,
            workspace_navigate,
            delegate_to_manager,
            end_call,
        ]
    )

    if settings.SANDBOX_ENABLED and not is_community_deployment():
        registry.register(run_python)
        registry.register(run_skill_script)
