"""Built-in application-access Microsoft 365 tools exposed to LangGraph agents."""

from .m365_client import (
    M365ToolError,
    execute_m365_tool_call,
    split_m365_tool_name,
    with_allowed_addresses,
)
from .m365_tools import M365_TOOLS

__all__ = [
    "M365_TOOLS",
    "M365ToolError",
    "execute_m365_tool_call",
    "split_m365_tool_name",
    "with_allowed_addresses",
]
