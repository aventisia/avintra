from langchain_core.tools import tool

VOICE_DELEGATE_TOOL_NAME = "delegate_to_manager"


@tool
def delegate_to_manager(reason: str) -> str:
    """
    Hand the caller to the configured manager agent. Call this only when the
    caller needs the manager's expertise or asks for a specialist. Pass the
    reason the caller needs the manager. After this call the manager answers;
    do not answer the caller yourself.
    """

    return (
        "Handover requested. The manager agent continues this conversation "
        f"with the caller. Reason: {reason}"
    )
