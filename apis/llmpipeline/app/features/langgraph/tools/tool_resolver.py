from __future__ import annotations

from langchain_core.tools import BaseTool
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_loader import load_custom_tools
from app.features.langgraph.tools.tool_config_utils import (
    TOOL_SOURCE_PLATFORM,
    configured_tool_roots,
    expand_tool_config,
    explicit_tool_source,
    field,
    platform_candidate_entries,
)
from app.features.langgraph.tools.m365 import with_allowed_addresses
from app.features.langgraph.tools.sandbox.automation_ee import (
    SAVE_AUTOMATION_TOOL_NAME,
)
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import (
    RUN_PYTHON_TOOL_NAME,
    home_chat_sandbox_offered,
    sandbox_offered,
)
from app.features.langgraph.tools.sandbox.skill_script_tool_ee import (
    RUN_SKILL_SCRIPT_TOOL_NAME,
)
from app.features.langgraph.tools.tool_loader import is_builtin_tool_name
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.voice_handover_tool import (
    VOICE_DELEGATE_TOOL_NAME,
    build_request_delegate_tool,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.llm_providers.services.corsair_sidecar_service import is_corsair_tool
from app.features.platform_tools.loader import (
    expands_to_corsair,
    resolve_platform_tools,
    withhold_platform_entries,
)


class ToolResolver:
    """
    Resolves tools that should be available to the LLM agent.
    """

    def __init__(
        self,
        registry: ToolRegistry,
        tool_names: list[str] | None = None,
    ):
        # Store tool registry reference.
        self.registry = registry
        self.tool_names = tool_names

    def resolve(self) -> list[BaseTool]:
        """
        Select tools for the current LLM request.

        Rules:
            - If a list of ``tool_names`` was provided during construction:
                Load only those requested tools.

            - Otherwise:
                Load all registered tools.
        """

        if self.tool_names:
            tools = self.registry.get_by_names(self.tool_names)
        else:
            tools = self.registry.get_all()

        return tools

    def resolve_from_request(
        self,
        tool_config: list | None,
    ) -> list[BaseTool]:
        """
        Backwards-compatible resolver used when the caller already knows the
        requested tool names from the request payload.
        """

        if tool_config:
            tool_names = [
                config.tool
                for config in tool_config
            ]
            tools = self.registry.get_by_names(tool_names)
        else:
            tools = self.registry.get_all()

        return tools


async def register_configured_custom_tools(
    request: LLMRequest,
    user: User,
    db_session: AsyncSession,
    registry: ToolRegistry,
) -> set[str]:
    """Load the request's configured custom tools and register them.

    Only entries without a platform marker are resolved here, scoped to the
    active environment, so a platform reference never falls back into the
    custom store. The previous ``FlowVersionId`` join could never match
    (the link table is dormant), so tools are resolved by their root name
    (``ai_Tools.Name``) instead.

    Returns the casefolded names of the custom store rows that were selected;
    platform resolution lets those win a shared name.
    """

    tool_names = configured_tool_roots(
        request.tool_config,
        exclude_source=TOOL_SOURCE_PLATFORM,
    )
    if not tool_names:
        return set()

    claimed_roots: set[str] = set()
    # IMPORTANT NOTE: only the Home chat catalog, whose entries the Workspace
    # API builds server-side, may repoint a custom tool's credential. A shared
    # agent flow must keep the tenant-configured credential: otherwise its
    # author could run the tool with the runner's own credential.
    credential_overrides = (
        {
            (field(config, "tool", "") or "").strip().casefold(): (
                field(config, "credential_id", ""),
                field(config, "credential_name", ""),
            )
            for config in (request.tool_config or [])
            if explicit_tool_source(config) != TOOL_SOURCE_PLATFORM
            and (
                field(config, "credential_id", "")
                or field(config, "credential_name", "")
            )
        }
        if request.action == "LandingChat"
        else {}
    )

    try:
        custom_tools = await load_custom_tools(
            session=db_session,
            tenant_id=user.tenant_id,
            tool_names=tool_names,
            workspace_api=f"https://{settings.APP_BASE_URL}/workspace",
            access_token=user.access_token,
            env_type=user.env_type,
            space_id=user.space_id,
            claimed_roots=claimed_roots,
            credential_overrides=credential_overrides,
        )
        custom_tools = [
            tool
            for tool in custom_tools
            if not is_builtin_tool_name(getattr(tool, "name", None))
        ]
        registry.register_many(custom_tools)
        if custom_tools:
            logger.debug(
                "Registered %d custom tools for tenant %s",
                len(custom_tools),
                user.tenant_id,
            )
    except Exception as exc:
        logger.warning(
            "Failed to load custom tools for tenant %s: %s",
            user.tenant_id,
            exc,
        )

    return claimed_roots


async def resolve_configured_platform_tools(
    request: LLMRequest,
    user: User,
    db_session: AsyncSession,
    custom_claimed_roots: set[str] | None = None,
) -> None:
    """Resolve platform candidates against the tenant's library catalog.

    Candidates are the entries explicitly marked platform plus unmarked
    entries, because requests written before the stores split carry no source
    and their library tools moved out of ``ai_tools``. Explicit custom entries
    are never candidates, and a custom tool that claimed the name always wins.
    An explicit platform entry that cannot be resolved is withheld, and so is an
    unmarked entry that would execute through Corsair; every other unmarked
    entry is left to the custom store.
    """

    candidates = platform_candidate_entries(request.tool_config or [])

    try:
        await resolve_platform_tools(
            platform_entries=candidates,
            tenant_id=user.tenant_id,
            db_session=db_session,
            custom_claimed_roots=custom_claimed_roots,
        )
    except Exception as exc:
        logger.warning(
            "Failed to resolve %d platform tool entries for tenant %s: %s",
            len(candidates),
            user.tenant_id,
            exc,
        )
        claimed = {root.strip().casefold() for root in (custom_claimed_roots or set())}
        withhold_platform_entries(
            [
                entry
                for entry in candidates
                if (field(entry, "tool", "") or "").strip().casefold() not in claimed
                and (
                    explicit_tool_source(entry) == TOOL_SOURCE_PLATFORM
                    or expands_to_corsair(entry)
                )
            ]
        )


async def resolve_configured_tools(
    request: LLMRequest,
    user: User,
    registry: ToolRegistry,
    db_session: AsyncSession | None = None,
) -> list[BaseTool]:
    """Return every tool action configured on the request.

    The chat graph resolves only the planner's per-message picks; a realtime
    session has no planner, so it exposes the configured set instead.
    """

    if db_session is not None:
        claimed_roots = await register_configured_custom_tools(
            request,
            user,
            db_session,
            registry,
        )
        await resolve_configured_platform_tools(
            request,
            user,
            db_session,
            claimed_roots,
        )

    return await resolve_tools(
        registry,
        expand_tool_config(request.tool_config or []),
        request,
    )


async def resolve_tools(
    tool_registry: ToolRegistry,
    selected_tool_names: list[str] | None,
    llm_request: LLMRequest | None = None,
) -> list[BaseTool]:
    """Resolve selected tool names to concrete tool instances."""

    if not selected_tool_names:
        return []

    # Custom tools registered for this turn win over a same-named Corsair path.
    tools: list[BaseTool] = []
    corsair_names: list[str] = []
    for name in selected_tool_names:
        if name.casefold() == RUN_PYTHON_TOOL_NAME and not sandbox_offered(llm_request):
            continue
        if name.casefold() in {
            RUN_SKILL_SCRIPT_TOOL_NAME,
            SAVE_AUTOMATION_TOOL_NAME,
        } and not home_chat_sandbox_offered(llm_request):
            continue
        if name == VOICE_DELEGATE_TOOL_NAME and llm_request is not None:
            if llm_request.is_voice_agent and (
                llm_request.manager_chain or llm_request.handover_targets
            ):
                tools.append(build_request_delegate_tool(llm_request))
                continue
        registered = tool_registry.get(name)
        if registered is not None:
            tools.append(
                with_allowed_addresses(registered, llm_request.tool_config)
                if llm_request is not None
                else registered
            )
        elif is_corsair_tool(name):
            corsair_names.append(name)

    if corsair_names and llm_request is not None:
        corsair_tools = await _build_corsair_tools_for_names(corsair_names, llm_request)
        tools.extend(corsair_tools)

    return tools


async def _build_corsair_tools_for_names(
    tool_names: list[str],
    llm_request: LLMRequest,
) -> list[BaseTool]:
    """Fetch sidecar schemas and build bindable Corsair tools.

    Only actions that are explicitly allowed by ``llm_request.tool_config``
    are fetched so the model cannot call unconfigured Corsair actions.
    """
    from app.features.langgraph.tools.corsair.corsair_tool_factory import (
        build_corsair_tools_from_schemas,
    )
    from app.features.llm_providers.services.corsair_sidecar_service import (
        fetch_corsair_schemas,
        parse_corsair_tool_name,
        to_corsair_action,
    )

    configs = llm_request.tool_config or []
    allowed: dict[str, set[str]] = {}
    for config in configs:
        tool = field(config, "tool", "")
        actions = {
            field(action, "action", "")
            for action in field(config, "actions", []) or []
        }
        plugin = (tool or "").strip().lower()
        allowed.setdefault(plugin, set()).update(
            to_corsair_action(plugin, action) for action in actions if action
        )

    fetch_configs = []
    wanted: set[str] = set()
    for name in tool_names:
        plugin, action = parse_corsair_tool_name(name)
        plugin = plugin.strip().lower()
        action = to_corsair_action(plugin, action)
        wanted.add(f"{plugin}.{action}")

        if action in allowed.get(plugin, set()):
            fetch_configs.append({"tool": plugin, "actions": [{"action": action}]})
        else:
            logger.warning(
                "Skipping unconfigured Corsair tool %s (plugin=%s action=%s)",
                name,
                plugin,
                action,
            )

    if not fetch_configs:
        return []

    try:
        schemas = await fetch_corsair_schemas(fetch_configs)
    except Exception:
        logger.exception("Failed to fetch Corsair schemas for tool binding")
        return []

    schemas = [s for s in schemas if s.get("name") in wanted]

    return build_corsair_tools_from_schemas(schemas)
