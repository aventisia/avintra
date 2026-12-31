"""Build and configure the LangGraph chat agent graph."""

import json
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import tools_condition

from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.checkpoint.memory import graph_memory
from app.features.langgraph.nodes.model_node import create_model_node
from app.features.langgraph.nodes.tool_node import create_tool_node
from app.features.langgraph.schemas.graph_state import ChatState
from app.features.langgraph.services.model_factory import create_chat_model
from app.features.langgraph.services.request_context import restore_request
from app.features.langgraph.services.tool_approval import (
    APPROVAL_DENIED,
    message_approval_marker,
)
from app.features.langgraph.services.tool_skill_selector import (
    select_tools_and_skills,
)
from app.features.langgraph.skills.skill_loader import (
    SKILL_SOURCE_AUTOMATIC,
    SKILL_SOURCE_TYPED,
    build_skill_prompt,
    expand_required_skill_names,
    has_runnable_skill_scripts,
    resolve_skill_configs,
    skill_matches_env,
)
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.sandbox.automation_ee import (
    SAVE_AUTOMATION_TOOL_NAME,
)
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import (
    RUN_PYTHON_TOOL_NAME,
    agent_sandbox_offered,
    home_chat_sandbox_offered,
    sandbox_offered,
)
from app.features.langgraph.tools.sandbox.skill_script_tool_ee import (
    RUN_SKILL_SCRIPT_TOOL_NAME,
)
from app.features.langgraph.tools.tool_config_utils import field, iter_tool_config_entries
from app.features.langgraph.tools.voice.voice_tools import (
    END_CALL_TOOL_NAME,
    HOLD_CALL_TOOL_NAME,
)
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_resolver import resolve_tools
from app.features.langgraph.tools.voice_handover_tool import (
    VOICE_DELEGATE_TOOL_NAME,
)
from app.features.langgraph.providers.web_search import (
    WEB_SEARCH_INSTRUCTION,
    web_search_enabled,
    web_search_replaces_function_tools,
    web_search_tool,
)
from app.features.llm_providers.chat_agent_response_schema import (
    CHAT_AGENT_RESPONSE_SCHEMA,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest

MAX_LANDING_AUTO_SKILLS = 3

_TOOLS_SEARCH_MAY_REPLACE = frozenset(
    {RUN_PYTHON_TOOL_NAME, SAVE_AUTOMATION_TOOL_NAME, "workspace_navigate"}
)


def build_chat_graph(
    request: LLMRequest,
    user: User,
    tool_registry: ToolRegistry,
    skill_registry: SkillRegistry,
    tool_names: list[str] | None = None,
    skill_names: list[str] | None = None,
) -> StateGraph:
    """
    Compile a chat LangGraph for a single request.

    Flow:
        START -> agent_selector -> model -> tools -> model -> END
    """

    # Create separate models:
    # - planner_model selects tools/skills
    # - model handles the actual conversation
    planner_model = create_chat_model(llm_request=request, user=user)
    model = create_chat_model(llm_request=request, user=user)

    builder = StateGraph(ChatState)

    # Seed the graph state with the original request and authenticated user
    # so downstream nodes (especially the tool executor) can access
    # credential/configuration details without closing over mutable objects.
    builder.add_node(
        "seed_request",
        _create_seed_request_node(request, user),
    )
    builder.add_edge(START, "seed_request")

    # First step: identify required tools and skills for this request
    builder.add_node(
        "agent_selector",
        _create_agent_selector_node(
            model=planner_model,
            tool_registry=tool_registry,
            skill_registry=skill_registry,
            request=request,
            user=user,
            explicit_tool_names=tool_names,
            explicit_skill_names=skill_names,
        ),
    )

    builder.add_edge("seed_request", "agent_selector")

    # Model node dynamically binds selected tools and skills
    builder.add_node(
        "model",
        _create_dynamic_model_node(
            model=model,
            tool_registry=tool_registry,
            llm_request=request,
        ),
    )

    builder.add_edge("agent_selector", "model")

    # Decide whether to execute tools or finish response
    builder.add_conditional_edges(
        "model",
        tools_condition,
        {
            "tools": "tools",
            "__end__": END,
        },
    )

    # Execute selected tools and return the result to the model, so a delegate
    # request can be spoken as a confirmation question.
    builder.add_node(
        "tools",
        _create_dynamic_tool_node(tool_registry, request),
    )

    builder.add_edge("tools", "model")

    return builder.compile(checkpointer=graph_memory)


def _create_seed_request_node(request: LLMRequest, user: User):
    """Write the original request and user into graph state metadata.

    The compiled graph is cached per conversation, so the request captured at
    build time goes stale after the first turn. ChatService passes the current
    request/user in the invocation input; prefer those and fall back to the
    build-time values (e.g. for resumptions without new input).
    """

    async def seed_request(state: ChatState):
        metadata = state.get("metadata") or {}
        # The merge_metadata reducer keeps other keys; this node owns only
        # request/user and prefers the per-invocation seed over build-time.
        return {
            "metadata": {
                "request": metadata.get("request") or request,
                "user": metadata.get("user") or user,
            }
        }

    return seed_request


def _create_agent_selector_node(
    model: BaseChatModel,
    tool_registry: ToolRegistry,
    skill_registry: SkillRegistry,
    request: LLMRequest,
    user: User,
    explicit_tool_names: list[str] | None = None,
    explicit_skill_names: list[str] | None = None,
):
    """
    Select tools and skills required for the current request.
    """

    _INLINE_SKILL_PATTERN = re.compile(r"(?:^|\s)/([A-Za-z0-9][A-Za-z0-9_-]*)")
    _INLINE_SKILL_RESERVED = {"new", "files"}

    def _extract_inline_skill_mentions(current_request: LLMRequest) -> list[str]:
        text = ""
        request_input = getattr(current_request, "input", None)
        if isinstance(request_input, str):
            text = request_input
        elif isinstance(request_input, list):
            for message in reversed(request_input):
                role = (
                    message.get("role")
                    if isinstance(message, dict)
                    else getattr(message, "role", None)
                )
                if role != "user":
                    continue
                content = (
                    message.get("content")
                    if isinstance(message, dict)
                    else getattr(message, "content", "")
                )
                if isinstance(content, str) and content.strip():
                    text = content
                    break
        names: list[str] = []
        for match in _INLINE_SKILL_PATTERN.finditer(text or ""):
            name = match.group(1)
            if name not in _INLINE_SKILL_RESERVED and name not in names:
                names.append(name)
            if len(names) >= 20:
                break
        return names

    _INLINE_SKILL_PATTERN = re.compile(r"(?:^|\s)/([A-Za-z0-9][A-Za-z0-9_-]*)")
    _INLINE_SKILL_RESERVED = {"new", "files"}

    def _extract_inline_skill_mentions(current_request: LLMRequest) -> list[str]:
        text = ""
        request_input = getattr(current_request, "input", None)
        if isinstance(request_input, str):
            text = request_input
        elif isinstance(request_input, list):
            for message in reversed(request_input):
                role = (
                    message.get("role")
                    if isinstance(message, dict)
                    else getattr(message, "role", None)
                )
                if role != "user":
                    continue
                content = (
                    message.get("content")
                    if isinstance(message, dict)
                    else getattr(message, "content", "")
                )
                if isinstance(content, str) and content.strip():
                    text = content
                    break
        names: list[str] = []
        for match in _INLINE_SKILL_PATTERN.finditer(text or ""):
            name = match.group(1)
            if name not in _INLINE_SKILL_RESERVED and name not in names:
                names.append(name)
            if len(names) >= 20:
                break
        return names

    async def identify_tools_and_skills(state: ChatState):
        metadata = state.get("metadata") or {}
        current_request = restore_request(metadata, request)
        selector_user = metadata.get("user")
        if not isinstance(selector_user, User):
            selector_user = user
        tenant_id = str(selector_user.tenant_id)
        selector_env_type = str(getattr(selector_user, "env_type", "") or "")
        accessible_skill_names = skill_registry.get_visible_skill_names(
            tenant_id,
            str(getattr(selector_user, "user_id", "") or ""),
            str(getattr(selector_user, "space_id", "") or ""),
            selector_env_type,
        )

        # Landing turns only bind connector tools the planner picked; navigation
        # and sandbox tools stay bound without a planning call.
        landing_always_bound_tools = {
            RUN_PYTHON_TOOL_NAME.casefold(),
            RUN_SKILL_SCRIPT_TOOL_NAME.casefold(),
            SAVE_AUTOMATION_TOOL_NAME,
            "workspace_navigate",
        }

        # Explicitly configured tools (via "Configure Tools") are the only tools
        # the agent may call. Chat turns are NOT force-bound: the ReAct planner
        # decides per-message which configured actions are relevant (Path B), so
        # a pure text/drafting request binds and executes nothing. Explicitly
        # attached skills follow the same per-message routing.
        configured_tool_names = list(explicit_tool_names or [])
        if sandbox_offered(current_request) and RUN_PYTHON_TOOL_NAME not in configured_tool_names:
            configured_tool_names.append(RUN_PYTHON_TOOL_NAME)
        elif not sandbox_offered(current_request) and RUN_PYTHON_TOOL_NAME in configured_tool_names:
            configured_tool_names.remove(RUN_PYTHON_TOOL_NAME)
        if home_chat_sandbox_offered(current_request) and SAVE_AUTOMATION_TOOL_NAME not in configured_tool_names:
            configured_tool_names.append(SAVE_AUTOMATION_TOOL_NAME)
        if current_request.is_voice_agent and (
            current_request.manager_chain or current_request.handover_targets
        ):
            if VOICE_DELEGATE_TOOL_NAME not in configured_tool_names:
                configured_tool_names.append(VOICE_DELEGATE_TOOL_NAME)
        elif VOICE_DELEGATE_TOOL_NAME in configured_tool_names:
            # IMPORTANT NOTE: the handover tool has no meaning outside a voice
            # call with a selectable agent, and its completion chunk is only
            # rendered by the voice channel.
            configured_tool_names.remove(VOICE_DELEGATE_TOOL_NAME)
        if current_request.is_voice_agent and END_CALL_TOOL_NAME not in configured_tool_names:
            configured_tool_names.append(END_CALL_TOOL_NAME)
        if current_request.is_voice_agent and HOLD_CALL_TOOL_NAME not in configured_tool_names:
            configured_tool_names.append(HOLD_CALL_TOOL_NAME)
        configured_tool_set = set(configured_tool_names)

        if explicit_skill_names:
            logger.debug(
                "Attached skills available for planner routing: %s",
                explicit_skill_names,
            )

        # IMPORTANT NOTE: the planner is an extra model call before every reply;
        # voice turns skip it and bind every configured capability, matching
        # the realtime bridge. Landing turns run it only over the member's
        # visible catalog and never drop a valid explicit pick.
        landing_visible_keys: set[str] | None = None
        typed_landing_keys: set[str] = set()
        if current_request.is_voice_agent:
            selected_tool_names = configured_tool_names
            planned_skill_names = list(explicit_skill_names or [])
        elif getattr(current_request, "action", None) == "LandingChat":
            # Home chat runs the planner only when connector tools are configured:
            # a planless turn keeps today's behaviour, and a planned connector
            # turn only binds the actions the planner flagged as relevant.
            connector_tool_names = [
                name
                for name in configured_tool_names
                if name.casefold() not in landing_always_bound_tools
            ]
            if connector_tool_names:
                selection = await select_tools_and_skills(
                    request=current_request,
                    user=selector_user,
                    tool_registry=tool_registry,
                    skill_registry=skill_registry,
                    tenant_id=tenant_id,
                    allowed_skill_names=[],
                    allowed_tool_names=connector_tool_names,
                    conversation_messages=state.get("messages"),
                )
                selected_connectors = {
                    name.casefold() for name in selection.tool_names
                }
                mentioned_connectors = {
                    name.casefold()
                    for config in (current_request.tool_config or [])
                    if field(config, "mentioned", False)
                    for name, _ in iter_tool_config_entries([config])
                }
                selected_tool_names = [
                    name
                    for name in configured_tool_names
                    if name.casefold() in landing_always_bound_tools
                    or name.casefold() in selected_connectors
                    or name.casefold() in mentioned_connectors
                ]
            else:
                selected_tool_names = configured_tool_names
            landing_visible_keys = set(accessible_skill_names)
            # IMPORTANT NOTE: the backend sends the exact `skills-to-select`
            # catalog for the member, space and environment; when it is absent
            # (older backend) only explicit picks run, as before.
            available_landing: list[str] = []
            available_keys: set[str] = set()
            for name in getattr(current_request, "available_skill_names", None) or []:
                if not isinstance(name, str) or not name.strip():
                    continue
                canonical = name.strip()
                key = canonical.casefold()
                if key not in landing_visible_keys or key in available_keys:
                    continue
                available_keys.add(key)
                available_landing.append(canonical)
            # IMPORTANT NOTE: request names are never proof of visibility; the
            # loaded owner/space/share allowlist gates explicit picks too.
            _explicit_casing_landing = {
                name.strip().casefold(): name.strip()
                for name in (explicit_skill_names or [])
                if name and name.strip()
            }
            _requested_landing = list(
                getattr(current_request, "skill_names", None) or []
            )
            explicit_landing_names: list[str] = []
            for name in _requested_landing:
                if not isinstance(name, str) or not name.strip():
                    continue
                key = name.strip().casefold()
                canonical = _explicit_casing_landing.get(key)
                if (
                    canonical
                    and key in landing_visible_keys
                    and canonical not in explicit_landing_names
                ):
                    explicit_landing_names.append(canonical)
            explicit_landing_closure = [
                name
                for name in expand_required_skill_names(
                    skill_registry,
                    explicit_landing_names,
                    tenant_id=tenant_id,
                    tenant_only=True,
                )
                if name.casefold() in landing_visible_keys
            ]

            typed_landing_keys = {
                name.casefold() for name in explicit_landing_names
            }
            auto_landing_names: list[str] = []
            if available_landing:
                explicit_keys = {
                    name.casefold() for name in explicit_landing_closure
                }
                auto_candidates = [
                    name
                    for name in available_landing
                    if name.casefold() not in explicit_keys
                ]
                if auto_candidates:
                    # IMPORTANT NOTE: landing skill auto-use is skills-only; it
                    # neither adds nor drops tools (connector planning ran
                    # above), and a planner failure adds no skill next to a
                    # typed pick.
                    selection = await select_tools_and_skills(
                        request=current_request,
                        user=selector_user,
                        tool_registry=tool_registry,
                        skill_registry=skill_registry,
                        tenant_id=tenant_id,
                        allowed_skill_names=auto_candidates,
                        allowed_tool_names=[],
                        conversation_messages=state.get("messages"),
                        required_skill_names=explicit_landing_closure,
                        fallback_to_all_skills=False,
                        max_skill_additions=MAX_LANDING_AUTO_SKILLS,
                    )
                    auto_by_key = {
                        name.casefold(): name for name in auto_candidates
                    }
                    auto_added_keys: set[str] = set()
                    for selected_name in selection.skill_names:
                        if not isinstance(selected_name, str):
                            continue
                        canonical = auto_by_key.get(selected_name.casefold())
                        if canonical is None:
                            continue
                        canonical_key = canonical.casefold()
                        if (
                            canonical_key in explicit_keys
                            or canonical_key in auto_added_keys
                        ):
                            continue
                        closure = expand_required_skill_names(
                            skill_registry,
                            [canonical],
                            tenant_id=tenant_id,
                            tenant_only=True,
                        )
                        visible_closure = [
                            name
                            for name in closure
                            if name.casefold() in landing_visible_keys
                        ]
                        new_keys = {
                            name.casefold()
                            for name in visible_closure
                            if name.casefold() not in explicit_keys
                            and name.casefold() not in auto_added_keys
                        }
                        if not new_keys:
                            continue
                        # IMPORTANT NOTE: cap every automatically added skill,
                        # including dependencies, so a planner rollout cannot
                        # grow the prompt without bound.
                        if (
                            len(auto_added_keys) + len(new_keys)
                            > MAX_LANDING_AUTO_SKILLS
                        ):
                            continue
                        auto_landing_names.append(canonical)
                        auto_added_keys.update(new_keys)

            planned_skill_names = list(explicit_landing_names)
            planned_keys = {name.casefold() for name in planned_skill_names}
            for name in auto_landing_names:
                if name.casefold() not in planned_keys:
                    planned_keys.add(name.casefold())
                    planned_skill_names.append(name)
        else:
            selection = await select_tools_and_skills(
                request=current_request,
                user=selector_user,
                tool_registry=tool_registry,
                skill_registry=skill_registry,
                tenant_id=tenant_id,
                allowed_skill_names=list(explicit_skill_names or []),
                allowed_tool_names=configured_tool_names,
                conversation_messages=state.get("messages"),
            )
            # Bind only configured actions the planner flagged as relevant. When
            # the planner selects none (e.g. writing/drafting), no tool is bound.
            selected_tool_names = [
                name for name in selection.tool_names if name in configured_tool_set
            ]
            if agent_sandbox_offered(current_request) and RUN_PYTHON_TOOL_NAME not in selected_tool_names:
                selected_tool_names.append(RUN_PYTHON_TOOL_NAME)
            # A `/skill` typed in the message forces that skill when it is one of
            # the agent's configured skills, so an explicit pick never depends on
            # the planner noticing the slash in the user text. Matching is
            # case-insensitive and forced names are canonicalized to the
            # configured casing; planner selections deduped via casefold.
            explicit_casing = {
                name.strip().casefold(): name.strip()
                for name in (explicit_skill_names or [])
                if name and name.strip()
            }
            allowed_skill_set = set(explicit_casing)
            selection_lower = {
                name.casefold() for name in selection.skill_names
            }
            forced_skill_names = [
                explicit_casing[name.casefold()]
                for name in _extract_inline_skill_mentions(current_request)
                if name.casefold() in allowed_skill_set
                and name.casefold() not in selection_lower
            ]
            planned_skill_names = [*selection.skill_names, *forced_skill_names]

        # IMPORTANT NOTE: resolution stays inside the tenant namespace
        # (database customs plus library rows). The platform filesystem
        # registry is never consulted, so removed codebase skills cannot
        # re-enter the prompt through stale agent configs.
        selected_skill_names = expand_required_skill_names(
            skill_registry,
            planned_skill_names,
            tenant_id=tenant_id,
            tenant_only=True,
        )
        skill_sources: dict[str, str] | None = None
        if landing_visible_keys is not None:
            # IMPORTANT NOTE: a requires edge must not pull a skill the member
            # cannot see into a landing turn's prompt.
            selected_skill_names = [
                name
                for name in selected_skill_names
                if name.casefold() in landing_visible_keys
            ]
            skill_sources = {
                name.casefold(): (
                    SKILL_SOURCE_TYPED
                    if name.casefold() in typed_landing_keys
                    else SKILL_SOURCE_AUTOMATIC
                )
                for name in selected_skill_names
            }
        selected_skills = resolve_skill_configs(
            skill_registry,
            selected_skill_names,
            tenant_id=tenant_id,
            tenant_only=True,
        )
        # IMPORTANT NOTE: the tenant namespace is process-wide and a concurrent
        # turn can replace it, so a name can resolve to the other environment's
        # row; only the turn's own environment may enter the prompt.
        selected_skills = [
            skill
            for skill in selected_skills
            if skill_matches_env(
                skill, str(getattr(selector_user, "env_type", "") or "")
            )
        ]
        script_skill_names = accessible_skill_names

        can_run_skill_scripts = home_chat_sandbox_offered(
            current_request
        ) and has_runnable_skill_scripts(
            selected_skills, script_skill_names, selector_env_type
        )
        for names in (configured_tool_names, selected_tool_names):
            offered = RUN_SKILL_SCRIPT_TOOL_NAME in names
            if can_run_skill_scripts and not offered:
                names.append(RUN_SKILL_SCRIPT_TOOL_NAME)
            elif not can_run_skill_scripts and offered:
                names.remove(RUN_SKILL_SCRIPT_TOOL_NAME)

        logger.info(
            "Agent identified tools/skills. tools=%s skills=%s",
            selected_tool_names,
            [skill.name for skill in selected_skills]
            if selected_skills else None,
        )

        # Store selected capabilities for later graph nodes
        return {
            "metadata": {
                **metadata,
                "selected_tool_names": selected_tool_names or None,
                "selected_skills": selected_skills,
                "skill_sources": skill_sources,
                "script_skill_names": sorted(script_skill_names) or None,
            }
        }

    return identify_tools_and_skills


def _prepend_instruction(instruction: str | None, prompt: str | None) -> str | None:
    if not instruction:
        return prompt
    return f"{instruction}\n\n{prompt}" if prompt else instruction


def _create_dynamic_model_node(
    model: BaseChatModel,
    tool_registry: ToolRegistry,
    llm_request: LLMRequest,
):
    """
    Create model node with runtime tool binding.
    """

    async def model_node_factory(state: ChatState):
        metadata = state.get("metadata") or {}

        selected_tool_names = metadata.get("selected_tool_names")
        selected_skills = metadata.get("selected_skills")
        # Prefer the request seeded for this turn; the closure request is the
        # graph-build-time request and goes stale in cached conversations.
        current_request = restore_request(metadata, llm_request)

        node_model = model

        # Load only tools selected by agent selector
        tools = await resolve_tools(
            tool_registry,
            selected_tool_names,
            current_request,
        )

        search_enabled = web_search_enabled(current_request)
        function_tools = tools
        # IMPORTANT NOTE: Gemini rejects google_search beside function declarations unless
        # tool_config.include_server_side_tool_invocations is set, and langchain-google-genai
        # 4.5.4 cannot replay the server tool-call parts that flag makes the API return. So a
        # turn that needs a connector or a skill script keeps its tools and does not search.
        if search_enabled and web_search_replaces_function_tools(current_request.provider):
            if all(tool.name in _TOOLS_SEARCH_MAY_REPLACE for tool in tools):
                function_tools = []
            else:
                search_enabled = False
        bound_tools = (
            [*function_tools, web_search_tool(current_request.provider)]
            if search_enabled
            else function_tools
        )

        # Enable tool calling when tools are available
        if bound_tools:
            logger.debug(
                "Binding selected tools: %s",
                [getattr(tool, "name", tool) for tool in bound_tools],
            )

            node_model = node_model.bind_tools(bound_tools)

        # Inject selected skill instructions into system prompt
        script_skill_names = set(metadata.get("script_skill_names") or [])
        turn_user = metadata.get("user")
        turn_env_type = str(getattr(turn_user, "env_type", "") or "")
        scripts_runnable = home_chat_sandbox_offered(
            current_request
        ) and has_runnable_skill_scripts(
            selected_skills, script_skill_names, turn_env_type
        )
        skill_prompt = build_skill_prompt(
            selected_skills,
            scripts_runnable=scripts_runnable,
            script_skill_names=script_skill_names,
            hide_runnable_scripts=home_chat_sandbox_offered(current_request),
            skill_sources=metadata.get("skill_sources"),
            # IMPORTANT NOTE: skill_sources is set only for Home chat turns; agent, voice and direct requests must stay untrusted.
            trusted=metadata.get("skill_sources") is not None,
        )

        # When a knowledge base is configured, add a directive that tells the
        # model to ground its answer in the injected "[Knowledge Base Context]"
        # block. This is independent of skill selection so the agent reliably
        # uses retrieved KB content even when no skill is applied.
        kb_directive = _build_kb_directive(current_request)
        skill_prompt = _prepend_instruction(kb_directive, skill_prompt)

        # When tools are bound, add a strong instruction that the model must
        # actually call them for matching requests rather than simulating the
        # action or apologizing.
        tool_instruction = _build_tool_instruction(function_tools)
        skill_prompt = _prepend_instruction(tool_instruction, skill_prompt)

        # A denial recorded earlier in the conversation otherwise makes the
        # model refuse to act even when the user explicitly asks again. When
        # the user re-requests an action they previously denied, tell the model
        # to call it; approval is requested again at execution time.
        retry_instruction = _build_denied_retry_instruction(
            state.get("messages"),
            function_tools,
        )
        skill_prompt = _prepend_instruction(retry_instruction, skill_prompt)
        if search_enabled:
            skill_prompt = _prepend_instruction(WEB_SEARCH_INSTRUCTION, skill_prompt)

        # Structured output cannot be combined with tool calling
        # because both control the model response format
        response_format = _get_response_format(current_request)
        structured = response_format is not None and not function_tools

        if structured:
            node_model = node_model.with_structured_output(
                schema=response_format,
                method="json_schema",
                strict=True,
            )

        return await create_model_node(
            model=node_model,
            skill_prompt=skill_prompt,
            max_short_term_turns=current_request.max_short_term_turns,
            stream=not structured,
            reply_fallback=sandbox_offered(current_request),
        )(state)

    return model_node_factory


def _create_dynamic_tool_node(tool_registry: ToolRegistry, request: LLMRequest):
    """
    Execute only the tools selected by agent selector.
    """

    async def tool_node_factory(state: ChatState):
        metadata = state.get("metadata") or {}

        selected_tool_names = metadata.get("selected_tool_names")
        # Credential/config lookups must use the current turn's request, not the
        # graph-build-time request captured in the closure.
        current_request = restore_request(metadata, request)

        # Resolve selected tool names into executable tools
        tools = await resolve_tools(
            tool_registry,
            selected_tool_names or [],
            current_request,
        )

        return await create_tool_node(tools, current_request)(state)

    return tool_node_factory


def _build_kb_directive(llm_request: LLMRequest) -> str | None:
    """Return a system instruction to ground answers in injected KB context.

    When one or more knowledge bases are configured (``kb_names``), the route
    injects a ``[Knowledge Base Context]`` block into the request input. This
    directive tells the model to use that context for fact-based questions.
    It is applied independently of skill selection so the agent reliably uses
    retrieved KB content even when no skill is triggered.
    """

    if not llm_request.kb_names:
        return None

    return (
        "A [Knowledge Base Context] block may be present in the conversation. "
        "Use it as the authoritative source of company-specific facts and policy "
        "information. When the user asks a factual or policy question, base your "
        "answer on the retrieved context. If the context says the knowledge base "
        "lookup failed, tell the user you could not check the knowledge base "
        "instead of saying no information was found. If the context does not "
        "contain the answer, say so rather than inventing information. Keep "
        "answers helpful and concise."
    )


def _build_tool_instruction(tools: list[BaseTool]) -> str | None:
    """Return a system instruction that guides the model to use bound tools."""

    if not tools:
        return None

    descriptions = []
    for tool in tools:
        desc = getattr(tool, "description", "") or ""
        # Preserve first sentence only to keep prompt concise.
        first_sentence = desc.split(".")[0].strip() if desc else ""
        if first_sentence:
            descriptions.append(f"- {tool.name}: {first_sentence}.")
        else:
            descriptions.append(f"- {tool.name}")

    return (
        "You have access to the following tools:\n"
        + "\n".join(descriptions)
        + "\n\n"
        "Call a tool only when the user explicitly requests that exact action. "
        "If the request can be answered with text (writing, drafting, rewriting, "
        "explaining, summarizing, or general questions), do not call any tool. "
        "Never call a tool to explore or verify. Do not claim you are unable to "
        "perform an action that a tool supports; call the tool."
    )


def _build_denied_retry_instruction(
    messages: list[Any] | None,
    tools: list[BaseTool],
) -> str | None:
    """Return an instruction to re-call tools the user previously denied.

    Denials stay in the conversation history, which otherwise makes the model
    refuse to act when the user explicitly asks for the action again. The
    directive only applies at the start of a new user turn: on post-tool
    continuations the tool has already run (or the denial was just delivered)
    and re-calling it would be wrong.
    """

    if not messages or not tools:
        return None

    # Only nudge on a fresh user turn (the latest message is the user request).
    if getattr(messages[-1], "type", None) != "human":
        return None

    denied_names = {
        str(getattr(message, "name", "") or "")
        for message in messages[:-1]
        if getattr(message, "type", None) == "tool"
        and message_approval_marker(message) == APPROVAL_DENIED
    }
    if not denied_names:
        return None

    # Model-facing Corsair names are sanitized (dots -> underscores); compare
    # on both forms so bound tools match their denial records.
    retry_names = [
        tool.name
        for tool in tools
        if tool.name in denied_names or tool.name.replace(".", "_") in denied_names
    ]
    if not retry_names:
        return None

    return (
        "Earlier in this conversation the user denied approval for: "
        + ", ".join(retry_names)
        + ". They have now asked for that action again. Call the tool again; "
        "the user will be asked to approve it."
    )


def _get_response_format(llm_request: LLMRequest) -> dict[str, Any] | None:
    """Return the JSON schema to use for structured output, if any."""

    if llm_request.is_chat_agent and llm_request.generate_followup_messages:
        schema = CHAT_AGENT_RESPONSE_SCHEMA

    elif llm_request.is_json_output:
        if llm_request.json_schema is None:
            raise ValueError(
                "JSON output requested but no JSON schema was provided."
            )

        schema = (
            json.loads(llm_request.json_schema)
            if isinstance(llm_request.json_schema, str)
            else llm_request.json_schema
        )

    else:
        return None

    schema.setdefault("title", "StructuredResponse")

    return schema
