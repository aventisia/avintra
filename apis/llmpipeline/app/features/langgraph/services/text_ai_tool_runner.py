"""Shared non-streaming Text AI tool loop for Studio Test and flow requests."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field as dataclass_field
from typing import Any

from langchain_core.messages import BaseMessage, ToolMessage

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.nodes.tool_node import _normalize_tool_calls
from app.features.langgraph.services.model_factory import create_chat_model
from app.features.langgraph.services.text_ai_finish_reason import (
    finish_reason_of,
    status_for_finish_reason,
)
from app.features.langgraph.services.text_ai_json_output import (
    bind_json_output,
    build_structured_model,
    parse_json_schema,
    with_json_instruction,
)
from app.features.langgraph.services.text_ai_messages import (
    build_text_ai_messages,
    message_text,
)
from app.features.langgraph.services.text_ai_usage import usage_totals
from app.features.langgraph.tools.tool_config_utils import field
from app.features.langgraph.tools.tool_executor import (
    TOOL_STATUS_ERROR,
    ToolExecutor,
)
from app.features.langgraph.tools.tool_loader import load_platform_tools
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.langgraph.tools.tool_resolver import resolve_configured_tools
from app.features.litellm.core.provider_registry import normalize_provider
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.llm_providers.llm_providers_utils import extract_json_from_llm_response

MAX_TEXT_AI_TOOL_ROUNDS = 5
SUPPORTED_TEXT_AI_TOOL_PROVIDERS = frozenset(
    {"openai", "anthropic", "gemini", "openrouter"}
)


@dataclass
class TextAIToolResult:
    output: Any
    finish_reason: str | None = None
    status: str = "completed"
    input_tokens: int = 0
    input_cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    output_reasoning_tokens: int = 0
    tools: list[dict] = dataclass_field(default_factory=list)
    time_taken: float = 0.0

    @property
    def has_usage(self) -> bool:
        return bool(
            self.input_tokens
            or self.input_cached_tokens
            or self.cache_write_tokens
            or self.output_tokens
        )


class TextAIToolRunError(Exception):
    def __init__(self, partial_result: TextAIToolResult, cause: Exception):
        super().__init__(str(cause))
        self.partial_result = partial_result
        self.cause = cause


def supports_text_ai_tools(provider: str | None) -> bool:
    return normalize_provider(provider or "") in SUPPORTED_TEXT_AI_TOOL_PROVIDERS


def filter_auto_tool_config(tool_config: list[Any] | None) -> list[Any]:
    """Return copies of configured tools with only automatic actions."""

    filtered: list[Any] = []
    for config in tool_config or []:
        actions = field(config, "actions", []) or []
        auto_actions = [
            action
            for action in actions
            if str(field(action, "approval", "") or "").strip().lower() == "auto"
        ]
        if not auto_actions:
            continue
        if isinstance(config, dict):
            copied_actions = [
                dict(action) if isinstance(action, dict) else action
                for action in auto_actions
            ]
            filtered.append({**config, "actions": copied_actions})
        else:
            copied_actions = [
                action.model_copy(deep=True) if hasattr(action, "model_copy") else action
                for action in auto_actions
            ]
            filtered.append(config.model_copy(update={"actions": copied_actions}, deep=True))
    return filtered


def _sanitized_request(request: LLMRequest) -> LLMRequest:
    max_tokens = request.max_output_tokens
    if max_tokens is not None and max_tokens <= 0:
        max_tokens = None
    return request.model_copy(
        update={
            "tool_config": filter_auto_tool_config(request.tool_config),
            "max_output_tokens": max_tokens,
            "action": "AgentExecution",
            "conversation_id": None,
            "is_temp_chat": False,
            "channel": "chat",
            "is_chat_agent": False,
            "is_voice_agent": False,
            "stream": False,
        }
    )


def _tool_content(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, default=str)


def _tool_outcome_status(message: BaseMessage) -> str:
    if (getattr(message, "additional_kwargs", None) or {}).get("worc_reconnect"):
        return "reconnect_required"
    return getattr(message, "status", None) or "success"


async def run_text_ai_tools(request: LLMRequest, user: User) -> TextAIToolResult:
    """Run one non-streaming Text AI request with its configured automatic tools."""

    start = time.perf_counter()
    sanitized = _sanitized_request(request)
    schema = parse_json_schema(sanitized)

    registry = ToolRegistry()
    load_platform_tools(registry)
    async with get_db_session_context(settings.POSTGRESQL_WORKSPACE_DB_NAME) as session:
        tools = await resolve_configured_tools(sanitized, user, registry, session)

    model = await asyncio.to_thread(
        create_chat_model,
        llm_request=sanitized,
        user=user,
        apply_reasoning_effort=True,
    )
    messages = await asyncio.to_thread(build_text_ai_messages, sanitized)
    structured_model = (
        build_structured_model(model, sanitized.provider, schema)
        if schema is not None
        else None
    )
    if schema is None and sanitized.is_json_output:
        messages = with_json_instruction(messages)
    loop_model = model.bind_tools(tools) if tools else model
    if schema is None and sanitized.is_json_output:
        loop_model = bind_json_output(
            loop_model,
            sanitized.provider,
            base_model=model,
            has_tools=bool(tools),
        )
    tool_executor = ToolExecutor(tools, sanitized, user, messages=messages)
    allowed_tool_names = {tool.name for tool in tools}

    input_tokens = 0
    input_cached_tokens = 0
    cache_write_tokens = 0
    output_tokens = 0
    output_reasoning_tokens = 0
    tool_outcomes: list[dict] = []

    def add_usage(message: BaseMessage) -> None:
        nonlocal input_tokens, input_cached_tokens, cache_write_tokens
        nonlocal output_tokens, output_reasoning_tokens
        in_tok, out_tok, cached_tok, cache_write_tok, reasoning_tok = usage_totals(
            message, sanitized.provider
        )
        input_tokens += in_tok
        output_tokens += out_tok
        input_cached_tokens += cached_tok
        cache_write_tokens += cache_write_tok
        output_reasoning_tokens += reasoning_tok

    final_text = ""
    finish_reason = None
    capped_without_answer = False

    try:
        if not (structured_model is not None and not tools):
            for round_index in range(MAX_TEXT_AI_TOOL_ROUNDS):
                ai_message = await loop_model.ainvoke(messages)
                add_usage(ai_message)
                finish_reason = finish_reason_of(ai_message)
                tool_calls = list(getattr(ai_message, "tool_calls", None) or [])
                if not tool_calls:
                    final_text = message_text(ai_message)
                    break
                if round_index == MAX_TEXT_AI_TOOL_ROUNDS - 1:
                    final_text = message_text(ai_message)
                    capped_without_answer = not final_text.strip()
                    break

                ai_message = _normalize_tool_calls(ai_message)
                messages.append(ai_message)
                for tool_call in ai_message.tool_calls:
                    tool_name = tool_call.get("name", "")
                    args = tool_call.get("args", {}) or {}
                    tool_call_id = tool_call.get("id", "") or ""
                    if tool_name not in allowed_tool_names:
                        tool_message = ToolMessage(
                            content=f"Tool '{tool_name}' is not configured for this agent.",
                            tool_call_id=tool_call_id,
                            name=tool_name,
                            status=TOOL_STATUS_ERROR,
                        )
                    else:
                        try:
                            tool_message = await tool_executor.execute(
                                tool_name,
                                args if isinstance(args, dict) else {},
                                tool_call_id=tool_call_id,
                            )
                        except Exception as exc:
                            logger.warning(
                                "Text AI tool failed for %s: %s", tool_name, exc
                            )
                            tool_message = ToolMessage(
                                content=f"Tool '{tool_name}' failed: {exc}",
                                tool_call_id=tool_call_id,
                                name=tool_name,
                                status=TOOL_STATUS_ERROR,
                            )
                    messages.append(tool_message)
                    tool_outcomes.append(
                        {
                            "tool_call_id": getattr(tool_message, "tool_call_id", "")
                            or tool_call_id,
                            "name": tool_name or getattr(tool_message, "name", ""),
                            "args": args,
                            "content": _tool_content(tool_message),
                            "status": _tool_outcome_status(tool_message),
                        }
                    )

        if structured_model is not None:
            structured_result = await structured_model.ainvoke(messages)
            raw_message = (
                structured_result.get("raw")
                if isinstance(structured_result, dict)
                else structured_result
            )
            if isinstance(raw_message, BaseMessage):
                add_usage(raw_message)
                finish_reason = finish_reason_of(raw_message) or finish_reason
            parsed = (
                structured_result.get("parsed")
                if isinstance(structured_result, dict)
                else None
            )
            if parsed is None:
                parsed = extract_json_from_llm_response(message_text(raw_message))
            output: Any = parsed
        elif sanitized.is_json_output:
            output = extract_json_from_llm_response(final_text)
        else:
            output = final_text
    except Exception as exc:
        partial_result = TextAIToolResult(
            output="",
            finish_reason="error",
            status="failed",
            input_tokens=input_tokens,
            input_cached_tokens=input_cached_tokens,
            cache_write_tokens=cache_write_tokens,
            output_tokens=output_tokens,
            output_reasoning_tokens=output_reasoning_tokens,
            tools=list(tool_outcomes),
            time_taken=round(time.perf_counter() - start, 2),
        )
        if partial_result.has_usage or partial_result.tools:
            raise TextAIToolRunError(partial_result, exc) from exc
        raise

    status = status_for_finish_reason(finish_reason)
    if capped_without_answer and structured_model is None and status == "completed":
        status = "incomplete"
    return TextAIToolResult(
        output=output,
        finish_reason=finish_reason,
        status=status,
        input_tokens=input_tokens,
        input_cached_tokens=input_cached_tokens,
        cache_write_tokens=cache_write_tokens,
        output_tokens=output_tokens,
        output_reasoning_tokens=output_reasoning_tokens,
        tools=tool_outcomes,
        time_taken=round(time.perf_counter() - start, 2),
    )
