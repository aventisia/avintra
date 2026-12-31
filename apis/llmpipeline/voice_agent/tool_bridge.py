"""LiveKit function tools for one realtime voice session.

A realtime provider runs the whole conversation itself, so it never reaches the
LangGraph tool node. This bridge exposes the configured ``approval == "auto"``
actions as LiveKit function tools and runs every call through the shared
``ToolExecutor``, which keeps credentials, Corsair, Outlook, and custom OpenAPI
behaviour identical to the pipeline. Human-approval actions are omitted because
a call has no approval UI.
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable

from langchain_core.tools import BaseTool
from livekit.agents import RunContext, llm

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.features.langgraph.tools.tool_config_utils import APPROVAL_AUTO
from app.features.langgraph.services.tool_approval import (
    build_tool_approval_map,
    canonical_tool_name,
)
from app.features.langgraph.tools.tool_executor import (
    TOOL_STATUS_ERROR,
    TOOL_STATUS_SUCCESS,
    ToolExecutor,
)
from app.features.langgraph.tools.tool_loader import load_platform_tools
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_resolver import resolve_configured_tools
from app.features.langgraph.tools.voice.voice_tools import (
    END_CALL_RESULT,
    END_CALL_TOOL_NAME,
    HOLD_CALL_RESULT,
    HOLD_CALL_TOOL_NAME,
    end_call,
    hold_call,
)
from app.features.llm_providers.llm_kb_retrieval import (
    KnowledgeBaseLookupError,
    search_knowledge,
)

from .chat_bridge import (
    KnowledgePrefetcher,
    build_voice_llm_request,
)
from .events import VoiceSessionEvents
from .handover import DelegateHandler, build_delegate_tool
from .metadata import VoiceJobClaims
from .stt_adapter import build_user

KNOWLEDGE_TOOL_NAME = "search_knowledge"
KNOWLEDGE_TOOL_DESCRIPTION = (
    "Search the knowledge bases configured for this agent. Call it before "
    "answering product, policy, or account questions so the answer is grounded."
)
KNOWLEDGE_SYSTEM_INSTRUCTION = (
    "Call search_knowledge once before answering a product, policy, or account "
    "question. If the result does not answer it, say so instead of searching again."
)
KNOWLEDGE_EMPTY_RESULT = "No matching knowledge base content was found."
KNOWLEDGE_FAILED_RESULT = (
    "Knowledge base lookup failed. Tell the caller you could not check the "
    "knowledge base instead of saying the topic is unknown."
)
KNOWLEDGE_REPEAT_RESULT = (
    "No further knowledge base results. Answer the caller with what you have."
)


def _as_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return json.dumps(content, default=str) if content is not None else ""


def _tool_request(claims: VoiceJobClaims, agent_settings: dict):
    """Build the request that carries tool and knowledge-base configuration.

    A realtime agent may have no chat-model selection: the provider generates
    the speech, so only the tool/KB fields of the request are read here.
    """

    effective_settings = agent_settings
    llm_settings = agent_settings.get("llm") or {}
    if not llm_settings.get("provider"):
        effective_settings = {**agent_settings, "llm": {**llm_settings, "provider": "openai"}}
    return build_voice_llm_request(claims, effective_settings, "")


def _parameters(tool: BaseTool) -> dict[str, Any]:
    """Return the tool's JSON schema parameters for the provider."""

    schema = getattr(tool, "args", None)
    if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
        return schema

    args_schema = getattr(tool, "args_schema", None)
    if isinstance(args_schema, type) and hasattr(args_schema, "model_json_schema"):
        return args_schema.model_json_schema()

    return {"type": "object", "properties": {}}


class RealtimeToolBridge:
    """Build the realtime function tools and execute their calls."""

    def __init__(
        self,
        claims: VoiceJobClaims,
        agent_settings: dict,
        events: VoiceSessionEvents,
        *,
        registry: ToolRegistry | None = None,
        on_tool_call: Callable[[dict], None] | None = None,
        blocked: Callable[[], bool] | None = None,
        knowledge: KnowledgePrefetcher | None = None,
        on_delegate: DelegateHandler | None = None,
        delegate_candidates: list[dict[str, Any]] | None = None,
    ) -> None:
        self._claims = claims
        self._agent_settings = agent_settings
        self._events = events
        self._on_tool_call = on_tool_call
        self._blocked = blocked
        self._knowledge = knowledge
        self._on_delegate = on_delegate
        self._delegate_candidates = list(delegate_candidates or [])
        self._registry = registry or ToolRegistry()
        self._request = _tool_request(claims, agent_settings)
        self._user = build_user(claims)
        self._executor = ToolExecutor([], None, None)
        self.has_knowledge_search = bool(
            (agent_settings.get("knowledgeBase") or {}).get("names")
            or []
        )

    async def build(self) -> list[llm.Tool]:
        """Return the tools a realtime session may call."""

        load_platform_tools(self._registry)

        configured: list[BaseTool] = []
        if self._request.tool_config:
            configured = await self._configured_tools()

        self._executor = ToolExecutor(configured, self._request, self._user)

        approval_map = build_tool_approval_map(self._request.tool_config)
        tools: list[llm.Tool] = []
        seen: set[str] = set()
        for tool in configured:
            canonical_name = canonical_tool_name(
                tool.name,
                self._executor.corsair_paths,
            )
            if approval_map.get(canonical_name) != APPROVAL_AUTO:
                continue
            if tool.name in seen:
                continue
            seen.add(tool.name)
            tools.append(self._function_tool(tool))

        if self.has_knowledge_search:
            tools.append(self._knowledge_tool())
        tools.append(self._end_call_tool())
        tools.append(self._hold_call_tool())
        if self._on_delegate is not None and self._delegate_candidates:
            tools.append(
                build_delegate_tool(self._delegate_candidates, self._on_delegate)
            )
        return tools

    async def _configured_tools(self) -> list[BaseTool]:
        try:
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME
            ) as session:
                return await resolve_configured_tools(
                    self._request,
                    self._user,
                    self._registry,
                    session,
                )
        except Exception:
            logger.exception(
                "[voice-agent] configured tool load failed conversation=%s",
                self._claims.conversation_id,
            )
            try:
                return await resolve_configured_tools(
                    self._request,
                    self._user,
                    self._registry,
                )
            except Exception:
                logger.exception(
                    "[voice-agent] configured tool resolve failed conversation=%s",
                    self._claims.conversation_id,
                )
                return []

    def _function_tool(self, tool: BaseTool) -> llm.Tool:
        tool_name = tool.name

        async def invoke(
            raw_arguments: dict[str, Any],
            ctx: RunContext,
        ) -> str:
            return await self._call(
                tool_name,
                raw_arguments,
                ctx.function_call.call_id,
            )

        return llm.function_tool(
            invoke,
            raw_schema={
                "name": tool_name,
                "description": tool.description or tool_name,
                "parameters": _parameters(tool),
            },
        )

    def _end_call_tool(self) -> llm.Tool:
        async def invoke(
            raw_arguments: dict[str, Any],
            ctx: RunContext,
        ) -> str:
            if self._blocked is not None and self._blocked():
                return "The call is still starting. Please wait."
            return self._run_control_tool(
                END_CALL_TOOL_NAME,
                {},
                ctx.function_call.call_id,
                END_CALL_RESULT,
            )

        return llm.function_tool(
            invoke,
            raw_schema={
                "name": END_CALL_TOOL_NAME,
                "description": end_call.description,
                "parameters": {"type": "object", "properties": {}},
            },
        )

    def _hold_call_tool(self) -> llm.Tool:
        async def invoke(
            raw_arguments: dict[str, Any],
            ctx: RunContext,
        ) -> str:
            if self._blocked is not None and self._blocked():
                return "The call is still starting. Please wait."
            args: dict[str, Any] = {}
            duration = (
                raw_arguments.get("duration_seconds")
                if isinstance(raw_arguments, dict)
                else None
            )
            if duration is not None:
                if (
                    isinstance(duration, bool)
                    or not isinstance(duration, (int, float))
                    or duration <= 0
                ):
                    error = "duration_seconds must be a positive number of seconds."
                    return self._run_control_tool(
                        HOLD_CALL_TOOL_NAME,
                        {"duration_seconds": duration},
                        ctx.function_call.call_id,
                        error,
                        status=TOOL_STATUS_ERROR,
                    )
                args["duration_seconds"] = duration
            return self._run_control_tool(
                HOLD_CALL_TOOL_NAME,
                args,
                ctx.function_call.call_id,
                HOLD_CALL_RESULT,
            )

        return llm.function_tool(
            invoke,
            raw_schema={
                "name": HOLD_CALL_TOOL_NAME,
                "description": hold_call.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "duration_seconds": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 3600,
                            "description": (
                                "Optional hold length in seconds. Omit to hold "
                                "until the caller speaks again."
                            ),
                        }
                    },
                },
            },
        )

    def _run_control_tool(
        self,
        tool_name: str,
        args: dict[str, Any],
        call_id: str,
        content: str,
        *,
        status: str = TOOL_STATUS_SUCCESS,
    ) -> str:
        started_at = time.perf_counter()
        self._publish_tool_started(
            tool_name=tool_name,
            args=args,
            call_id=call_id,
        )
        self._publish_tool_call(
            tool_name=tool_name,
            args=args,
            call_id=call_id,
            content=content,
            status=status,
            started_at=started_at,
        )
        return content

    def _knowledge_tool(self) -> llm.Tool:
        async def invoke(
            raw_arguments: dict[str, Any],
            ctx: RunContext,
        ) -> str:
            query = str(raw_arguments.get("query") or "")
            return await self._search_knowledge(
                query,
                ctx.function_call.call_id,
            )

        return llm.function_tool(
            invoke,
            raw_schema={
                "name": KNOWLEDGE_TOOL_NAME,
                "description": KNOWLEDGE_TOOL_DESCRIPTION,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "What to look up in the knowledge bases.",
                        }
                    },
                    "required": ["query"],
                },
            },
        )

    async def _call(
        self,
        tool_name: str,
        args: dict[str, Any],
        call_id: str,
    ) -> str:
        # IMPORTANT NOTE: no tool may run while the recording decision is pending;
        # the model's own answer to the caller is not the only thing to block.
        if self._blocked is not None and self._blocked():
            return "The call is still starting. Please wait."
        started_at = time.perf_counter()
        try:
            message = await self._executor.execute(
                tool_name,
                args,
                tool_call_id=call_id,
            )
            status = message.status or TOOL_STATUS_SUCCESS
            content = _as_text(message.content)
        except Exception:
            logger.exception(
                "[voice-agent] tool failed name=%s conversation=%s",
                tool_name,
                self._claims.conversation_id,
            )
            status = TOOL_STATUS_ERROR
            content = f"The tool '{tool_name}' could not complete."

        self._publish_tool_call(
            tool_name=tool_name,
            args=args,
            call_id=call_id,
            content=content,
            status=status,
            started_at=started_at,
        )
        return content

    async def _search_knowledge(self, query: str, call_id: str) -> str:
        if self._blocked is not None and self._blocked():
            return "The call is still starting. Please wait."
        started_at = time.perf_counter()
        content = ""
        status = TOOL_STATUS_SUCCESS
        source = "miss"
        try:
            cached = (
                await self._knowledge.take(query)
                if self._knowledge is not None
                else None
            )
            if cached is not None:
                source = "hit"
                content = cached
            elif self._knowledge is not None and not self._knowledge.claim_search():
                source = "repeat"
                content = KNOWLEDGE_REPEAT_RESULT
            else:
                content = await search_knowledge(query, self._request, self._user)
        except KnowledgeBaseLookupError as exc:
            logger.warning(
                "[voice-agent] knowledge search failed conversation=%s error=%s",
                self._claims.conversation_id,
                type(exc).__name__,
            )
            status = TOOL_STATUS_ERROR
            content = KNOWLEDGE_FAILED_RESULT
        except Exception:
            logger.exception(
                "[voice-agent] knowledge search failed conversation=%s",
                self._claims.conversation_id,
            )
            status = TOOL_STATUS_ERROR
            content = KNOWLEDGE_FAILED_RESULT
        else:
            content = content or KNOWLEDGE_EMPTY_RESULT

        logger.info(
            "[voice-agent] knowledge search source=%s status=%s took_ms=%d conversation=%s",
            source,
            status,
            round((time.perf_counter() - started_at) * 1000),
            self._claims.conversation_id,
        )
        self._publish_tool_call(
            tool_name=KNOWLEDGE_TOOL_NAME,
            args={"query": query},
            call_id=call_id,
            content=content,
            status=status,
            started_at=started_at,
        )
        return content

    def _publish_tool_started(
        self,
        *,
        tool_name: str,
        args: dict[str, Any],
        call_id: str,
    ) -> None:
        turn_id = self._events.current_turn_id()
        self._events.tool_call(
            {
                "tool_call_id": call_id,
                "name": tool_name,
                "args": args,
                "turnId": turn_id,
            },
            turn_id=turn_id,
        )

    def _publish_tool_call(
        self,
        *,
        tool_name: str,
        args: dict[str, Any],
        call_id: str,
        content: str,
        status: str,
        started_at: float,
    ) -> None:
        turn_id = self._events.current_turn_id()
        payload = {
            "tool_call_id": call_id,
            "name": tool_name,
            "args": args,
            "content": content,
            "status": status,
            "duration_ms": max(
                0,
                round((time.perf_counter() - started_at) * 1000),
            ),
            "turnId": turn_id,
        }
        self._events.tool_call(payload, turn_id=turn_id)
        if self._on_tool_call is not None:
            self._on_tool_call(payload)
