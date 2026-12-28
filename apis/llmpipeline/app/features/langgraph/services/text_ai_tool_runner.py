"""Shared non-streaming Text AI tool loop for Studio Test and flow requests."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field as dataclass_field
from typing import Any

from fastapi import HTTPException
from jsonschema import SchemaError
from jsonschema.validators import validator_for
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.nodes.tool_node import _normalize_tool_calls
from app.features.langgraph.services.model_factory import create_chat_model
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
from app.utils.file_converter_utils import (
    data_uri_mime,
    file_input_filename,
    file_to_base64,
)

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


def _file_block(file_input: str) -> dict | None:
    data_uri = file_to_base64(file_input)
    if not data_uri or "," not in data_uri:
        return None
    mime_type = data_uri_mime(data_uri)
    encoded = data_uri.split(",", 1)[1]
    if mime_type.startswith("image/"):
        return {"type": "image", "base64": encoded, "mime_type": mime_type}
    return {
        "type": "file",
        "base64": encoded,
        "mime_type": mime_type,
        "filename": file_input_filename(file_input, default="file"),
    }


def build_text_ai_messages(request: LLMRequest) -> list[BaseMessage]:
    messages: list[BaseMessage] = []
    if isinstance(request.input, str):
        messages.append(HumanMessage(content=request.input))
    else:
        for message in request.input:
            role = field(message, "role", "user")
            content = field(message, "content", "")
            if role in ("system", "developer"):
                messages.append(SystemMessage(content=content))
            elif role in ("assistant", "model"):
                messages.append(AIMessage(content=content))
            else:
                messages.append(HumanMessage(content=content))

    if request.files:
        blocks = [
            block
            for file_input in request.files
            if (block := _file_block(file_input)) is not None
        ]
        if blocks:
            last_human = next(
                (message for message in reversed(messages) if isinstance(message, HumanMessage)),
                None,
            )
            if last_human is None:
                messages.append(HumanMessage(content=blocks))
            elif isinstance(last_human.content, str):
                last_human.content = [{"type": "text", "text": last_human.content}, *blocks]
            elif isinstance(last_human.content, list):
                last_human.content = [*last_human.content, *blocks]
            else:
                last_human.content = [*blocks]
    return messages


def _safe_int(value: Any) -> int:
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def _usage_totals(message: BaseMessage, provider: str) -> tuple[int, int, int, int, int]:
    usage = getattr(message, "usage_metadata", None) or {}
    metadata = getattr(message, "response_metadata", None) or {}
    token_usage = metadata.get("token_usage") or metadata.get("usage") or {}

    input_tokens = _safe_int(usage.get("input_tokens")) or _safe_int(
        token_usage.get("prompt_tokens") or token_usage.get("input_tokens")
    )
    output_tokens = _safe_int(usage.get("output_tokens")) or _safe_int(
        token_usage.get("completion_tokens") or token_usage.get("output_tokens")
    )
    input_details = (
        usage.get("input_token_details")
        or token_usage.get("input_token_details")
        or token_usage.get("prompt_tokens_details")
        or {}
    )
    output_details = (
        usage.get("output_token_details")
        or token_usage.get("output_token_details")
        or token_usage.get("completion_tokens_details")
        or {}
    )
    cached_tokens = _safe_int(input_details.get("cache_read")) or _safe_int(
        input_details.get("cached_tokens")
    )
    cache_write_tokens = _safe_int(
        input_details.get("ephemeral_5m_input_tokens")
    ) + _safe_int(input_details.get("ephemeral_1h_input_tokens"))
    if not cache_write_tokens:
        cache_write_tokens = _safe_int(input_details.get("cache_creation")) or _safe_int(
            input_details.get("cache_write_tokens")
        )
    # IMPORTANT NOTE: Anthropic's LangChain usage metadata adds cache reads and
    # writes into input_tokens, while its API and credit ledger bill base input,
    # cache reads and cache writes separately.
    if normalize_provider(provider) == "anthropic":
        input_tokens = max(input_tokens - cached_tokens - cache_write_tokens, 0)
    reasoning_tokens = _safe_int(output_details.get("reasoning")) or _safe_int(
        output_details.get("reasoning_tokens")
    )
    return (
        input_tokens,
        output_tokens,
        cached_tokens,
        cache_write_tokens,
        reasoning_tokens,
    )


def _message_text(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                if part.get("type") in ("text", "output_text", "input_text") or "text" in part:
                    parts.append(str(part.get("text", "")))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return str(content or "")


_FINISH_REASON_ALIASES: dict[str, str] = {
    "stop": "stop",
    "completed": "stop",
    "end_turn": "stop",
    "stop_sequence": "stop",
    "length": "length",
    "max_tokens": "length",
    "max_output_tokens": "length",
    "max_tokens_reached": "length",
    "tool_call": "tool_call",
    "tool_calls": "tool_call",
    "function_call": "tool_call",
    "tool_use": "tool_call",
    "content_filter": "content_filter",
    "safety": "content_filter",
    "recitation": "content_filter",
    "language": "content_filter",
    "blocklist": "content_filter",
    "prohibited_content": "content_filter",
    "spii": "content_filter",
    "image_safety": "content_filter",
    "image_prohibited_content": "content_filter",
    "image_recitation": "content_filter",
    "refusal": "refusal",
    "refused": "refusal",
    "context_exceeded": "context_exceeded",
    "model_context_window_exceeded": "context_exceeded",
    "pause_turn": "pause_turn",
    "error": "error",
    "failed": "error",
    "malformed_function_call": "error",
    "unexpected_tool_call": "error",
    "too_many_tool_calls": "error",
    "missing_thought_signature": "error",
    "no_image": "error",
    "image_other": "error",
    "other": "error",
}


def _map_finish_reason(reason: Any, *, keep_normalized_other: bool = False) -> str | None:
    if reason is None:
        return None
    value = str(reason).strip()
    if not value:
        return None
    lowered = value.lower()
    if keep_normalized_other and lowered == "other":
        return "other"
    return _FINISH_REASON_ALIASES.get(lowered, value)


def _finish_reason(message: BaseMessage) -> str | None:
    metadata = getattr(message, "response_metadata", None) or {}
    reason = metadata.get("finish_reason") or metadata.get("stop_reason")
    if reason is None:
        token_usage = metadata.get("token_usage") or {}
        reason = token_usage.get("finish_reason")
    mapped = _map_finish_reason(reason)
    if mapped == "pause_turn":
        return mapped
    normalized = _map_finish_reason(
        metadata.get("normalized_finish_reason"), keep_normalized_other=True
    )
    if normalized and (normalized != "other" or not mapped):
        return normalized
    return mapped


def _status_for_finish_reason(reason: str | None) -> str:
    mapped = _map_finish_reason(reason, keep_normalized_other=True) or reason
    if mapped in ("length", "pause_turn", "context_exceeded"):
        return "incomplete"
    if mapped in ("content_filter", "refusal", "error"):
        return "failed"
    return "completed"


def _tool_content(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, default=str)


def _tool_outcome_status(message: BaseMessage) -> str:
    if (getattr(message, "additional_kwargs", None) or {}).get("worc_reconnect"):
        return "reconnect_required"
    return getattr(message, "status", None) or "success"


def _with_json_instruction(messages: list[BaseMessage]) -> list[BaseMessage]:
    instruction = "Return your response in valid JSON format."
    for index, message in enumerate(messages):
        if isinstance(message, SystemMessage) and isinstance(message.content, str):
            updated = message.model_copy(
                update={"content": f"{message.content}\n{instruction}"}
            )
            return [*messages[:index], updated, *messages[index + 1 :]]
    return [SystemMessage(content=instruction), *messages]


def _json_output_bind_kwargs(
    base_model: Any, provider: str, *, has_tools: bool
) -> dict[str, Any]:
    canonical = normalize_provider(provider)
    if canonical == "openai":
        uses_responses_api = getattr(base_model, "_use_responses_api", None)
        payload = {"tools": [{"type": "function"}]} if has_tools else {}
        if callable(uses_responses_api) and uses_responses_api(payload):
            return {"response_format": {"type": "json_object"}}
        # IMPORTANT NOTE: ChatOpenAI routes a top-level response_format through the
        # SDK's structured-output parser, which rejects non-strict function tools;
        # pass JSON mode through extra_body on Chat Completions instead.
        extra_body = dict(getattr(base_model, "extra_body", None) or {})
        extra_body["response_format"] = {"type": "json_object"}
        return {"extra_body": extra_body}
    if canonical == "openrouter":
        return {"response_format": {"type": "json_object"}}
    # IMPORTANT NOTE: Gemini rejects response_mime_type=application/json in a
    # request that also carries function declarations, so tools stay prompt-guided.
    if canonical == "gemini" and not has_tools:
        return {"response_mime_type": "application/json"}
    return {}


def _bind_json_output(model, provider: str, *, base_model: Any = None, has_tools: bool = False):
    kwargs = _json_output_bind_kwargs(
        base_model or model, provider, has_tools=has_tools
    )
    return model.bind(**kwargs) if kwargs else model


def _parse_json_schema(request: LLMRequest) -> dict | None:
    schema = request.json_schema
    if schema is None:
        return None
    if isinstance(schema, str):
        schema = schema.strip()
        if not schema:
            return None
        try:
            parsed = json.loads(schema)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail="The provided json_schema is not valid JSON.",
            ) from exc
        schema = parsed
    if not isinstance(schema, dict) or not schema:
        return None
    schema = dict(schema)
    # IMPORTANT NOTE: LangChain's provider schema converters expect a top-level
    # title for a JSON-schema dict; the Chat AI graph supplies the same default.
    schema.setdefault("title", "StructuredResponse")
    try:
        validator_for(schema).check_schema(schema)
    except SchemaError as exc:
        raise HTTPException(
            status_code=400,
            detail="The provided json_schema is not a valid JSON schema.",
        ) from exc
    return schema


def _build_structured_model(model: Any, provider: str, schema: dict[str, Any]) -> Any:
    if normalize_provider(provider) == "openai":
        # IMPORTANT NOTE: ChatOpenAI's strict path converts a JSON schema to a
        # function schema, which requires root properties and makes optional
        # properties required. Send the raw schema non-strict, matching the v2
        # no-tools OpenAI path.
        return model.with_structured_output(
            schema={"name": "StructuredResponse", "schema": schema, "strict": False},
            method="json_schema",
            strict=False,
            include_raw=True,
        )
    return model.with_structured_output(
        schema=schema,
        method="json_schema",
        strict=True,
        include_raw=True,
    )


async def run_text_ai_tools(request: LLMRequest, user: User) -> TextAIToolResult:
    """Run one non-streaming Text AI request with its configured automatic tools."""

    start = time.perf_counter()
    sanitized = _sanitized_request(request)
    schema = _parse_json_schema(sanitized)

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
        _build_structured_model(model, sanitized.provider, schema)
        if schema is not None
        else None
    )
    if schema is None and sanitized.is_json_output:
        messages = _with_json_instruction(messages)
    loop_model = model.bind_tools(tools) if tools else model
    if schema is None and sanitized.is_json_output:
        loop_model = _bind_json_output(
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
        in_tok, out_tok, cached_tok, cache_write_tok, reasoning_tok = _usage_totals(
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
                finish_reason = _finish_reason(ai_message)
                tool_calls = list(getattr(ai_message, "tool_calls", None) or [])
                if not tool_calls:
                    final_text = _message_text(ai_message)
                    break
                if round_index == MAX_TEXT_AI_TOOL_ROUNDS - 1:
                    final_text = _message_text(ai_message)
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
                finish_reason = _finish_reason(raw_message) or finish_reason
            parsed = (
                structured_result.get("parsed")
                if isinstance(structured_result, dict)
                else None
            )
            if parsed is None:
                parsed = extract_json_from_llm_response(_message_text(raw_message))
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

    status = _status_for_finish_reason(finish_reason)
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
