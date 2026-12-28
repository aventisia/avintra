# Anthropic text generation for the v2 route, served by the official Anthropic library's Messages API.
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import AsyncIterator

from anthropic import AnthropicError
from fastapi import HTTPException
from litellm.llms.anthropic.chat.transformation import AnthropicConfig

from app.features.auth.authenticated_user import User
from app.features.llm_providers.anthropic_sdk import (
    GENERATION_TIMEOUT_SECONDS,
    build_client,
    model_capabilities,
    normalize_anthropic_model_id,
    readable_error,
    split_data_uri,
    supports_effort_level,
    supports_reasoning_effort,
)

from ..core.credentials import resolve_credentials
from ..core.schemas import LLMGenerationRequest

_RESPONSE_FORMAT_TOOL = "json_tool_call"
_UNFORCED_TOOL_DESCRIPTION = (
    "When you are ready to answer, call this tool with your final answer as its input. "
    "Do not reply in plain text."
)
_OPERATOR_NOTE = (
    "Operator note (not from the user): the following was originally a mid-conversation "
    "system-role reminder."
)
_EMPTY_TEXT_PLACEHOLDER = "[System: Empty message content sanitised to satisfy protocol]"
_ALLOWED_EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max", "none")
_BUDGET_BY_EFFORT = {
    "minimal": 1024,
    "low": 1024,
    "medium": 2048,
    "high": 4096,
    "xhigh": 8192,
    "max": 16384,
}
_EFFORT_BY_EFFORT = {
    "minimal": "low",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "xhigh",
    "max": "max",
}
_LEGACY_MAX_TOKENS_HEADROOM = 4096


@dataclass
class AnthropicText:
    output: str
    finish_reason: str | None
    input_tokens: int
    output_tokens: int
    input_cached_tokens: int = 0


@dataclass
class AnthropicTextPiece:
    text: str = ""
    final: AnthropicText | None = None


def _image_block(block: dict) -> dict:
    image_url = block.get("image_url")
    url = image_url.get("url") if isinstance(image_url, dict) else image_url
    if not isinstance(url, str):
        url = ""
    if url.startswith("data:"):
        mime, data = split_data_uri(url)
        return {"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}}
    return {"type": "image", "source": {"type": "url", "url": url}}


def _document_block(block: dict) -> dict:
    file = block.get("file") if isinstance(block.get("file"), dict) else {}
    file_data = file.get("file_data") or ""
    mime, data = split_data_uri(file_data if isinstance(file_data, str) else "")
    if mime == "application/octet-stream" and isinstance(file.get("format"), str):
        mime = file["format"]
    return {"type": "document", "source": {"type": "base64", "media_type": mime, "data": data}}


def _content_blocks(content) -> list[dict]:
    if isinstance(content, str):
        text = content if content.strip() else _EMPTY_TEXT_PLACEHOLDER
        return [{"type": "text", "text": text}]
    if not isinstance(content, list):
        return [{"type": "text", "text": _EMPTY_TEXT_PLACEHOLDER}]
    blocks: list[dict] = []
    for block in content:
        if isinstance(block, str):
            text = block if block.strip() else _EMPTY_TEXT_PLACEHOLDER
            blocks.append({"type": "text", "text": text})
        elif isinstance(block, dict):
            kind = block.get("type")
            if kind == "text":
                text = block.get("text", "")
                if not isinstance(text, str):
                    text = str(text)
                if not text.strip():
                    text = _EMPTY_TEXT_PLACEHOLDER
                blocks.append({"type": "text", "text": text})
            elif kind == "image_url":
                blocks.append(_image_block(block))
            elif kind == "file":
                blocks.append(_document_block(block))
    return blocks or [{"type": "text", "text": _EMPTY_TEXT_PLACEHOLDER}]


def _system_blocks(content) -> list[dict]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    if isinstance(content, list):
        blocks = []
        for block in content:
            if isinstance(block, str) and block:
                blocks.append({"type": "text", "text": block})
            elif isinstance(block, dict):
                text = block.get("text")
                if block.get("type") == "text" and isinstance(text, str) and text:
                    blocks.append({"type": "text", "text": text})
        return blocks
    return []


def _prepare_messages(messages: list[dict]) -> tuple[list[dict], list[dict]]:
    prepared = []
    for message in messages:
        role = message.get("role")
        if role == "model":
            role = "assistant"
        elif role == "developer":
            role = "system"
        if role == "system":
            blocks = _system_blocks(message.get("content"))
            if blocks:
                prepared.append({"role": "system", "blocks": blocks})
        else:
            prepared.append({"role": role, "blocks": _content_blocks(message.get("content"))})

    leading_count = 0
    while leading_count < len(prepared) and prepared[leading_count]["role"] == "system":
        leading_count += 1
    system_blocks = [block for message in prepared[:leading_count] for block in message["blocks"]]
    return system_blocks, prepared[leading_count:]


def _merge_consecutive(items: list[dict]) -> list[dict]:
    merged: list[dict] = []
    for item in items:
        if merged and merged[-1]["role"] == item["role"] and item["role"] in ("user", "assistant", "system"):
            merged[-1]["content"].extend(item["content"])
        else:
            merged.append({"role": item["role"], "content": list(item["content"])})
    return merged


def _convert_mid_system(messages: list[dict], supported: bool) -> list[dict]:
    if not supported:
        converted = []
        for message in messages:
            if message["role"] == "system":
                content = [{"type": "text", "text": _OPERATOR_NOTE}, *message["blocks"]]
                converted.append({"role": "user", "content": content})
            else:
                converted.append({"role": message["role"], "content": list(message["blocks"])})
        return _merge_consecutive(converted)

    blocks: list[dict] = []
    block_index_by_index: dict[int, int] = {}
    for index, message in enumerate(messages):
        if message["role"] == "system":
            continue
        is_user = message["role"] == "user"
        if blocks and blocks[-1]["is_user"] == is_user:
            blocks[-1]["indices"].append(index)
        else:
            blocks.append({"is_user": is_user, "indices": [index]})
        block_index_by_index[index] = len(blocks) - 1

    runs: list[tuple[int, int]] = []
    index = 0
    while index < len(messages):
        if messages[index]["role"] != "system":
            index += 1
            continue
        start = index
        while index < len(messages) and messages[index]["role"] == "system":
            index += 1
        runs.append((start, index))

    anchored: dict[int, list[dict]] = {}
    converted_after: dict[int, list[dict]] = {}
    for start, end in runs:
        previous = start - 1
        next_index = end
        neighbor = None
        if messages[previous]["role"] == "user":
            neighbor = previous
        elif next_index < len(messages) and messages[next_index]["role"] == "user":
            neighbor = next_index
        if neighbor is not None:
            block_index = block_index_by_index[neighbor]
            anchored.setdefault(block_index, []).extend(
                block for idx in range(start, end) for block in messages[idx]["blocks"]
            )
        else:
            converted_after[previous] = [
                {"role": "user", "content": [{"type": "text", "text": _OPERATOR_NOTE}, *messages[idx]["blocks"]]}
                for idx in range(start, end)
            ]

    placed: list[dict] = []
    for block_index, block in enumerate(blocks):
        for message_index in block["indices"]:
            message = messages[message_index]
            placed.append({"role": message["role"], "content": list(message["blocks"])})
            placed.extend(converted_after.get(message_index, []))
        if anchored.get(block_index):
            placed.append({"role": "system", "content": anchored[block_index]})
    return _merge_consecutive(placed)


def _strip_final_assistant_whitespace(messages: list[dict]) -> None:
    if not messages or messages[-1]["role"] != "assistant":
        return
    for block in messages[-1]["content"]:
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            block["text"] = block["text"].rstrip()


def _request_messages(messages: list[dict], model: str) -> tuple[list[dict] | None, list[dict]]:
    system_blocks, rest = _prepare_messages(messages)
    mid_conversation = model_capabilities(model)["mid_conversation_system"]
    wire_messages = _convert_mid_system(rest, mid_conversation)
    _strip_final_assistant_whitespace(wire_messages)
    return (system_blocks or None), wire_messages


def _reasoning_params(effort: str | None, capabilities: dict[str, bool]) -> tuple[dict | None, dict | None]:
    if not effort:
        return None, None
    if effort not in _ALLOWED_EFFORTS:
        if capabilities["adaptive_thinking"]:
            raise ValueError(
                f"Invalid reasoning_effort: {effort!r}. Must be one of: 'minimal', 'low', 'medium', "
                "'high', 'xhigh', 'max', 'none'"
            )
        raise ValueError(
            f"Unmapped reasoning effort: {effort!r}. Must be one of: 'minimal', 'low', 'medium', "
            "'high', 'xhigh', 'max', 'none'."
        )
    if effort == "none":
        if capabilities["thinking_always_on"]:
            if capabilities["between_tools_thinking"]:
                return {"type": "between_tools"}, None
            return None, None
        if capabilities["thinking_on_by_default"]:
            return {"type": "disabled"}, None
        return None, None
    if capabilities["adaptive_thinking"]:
        return {"type": "adaptive", "display": "summarized"}, {"effort": _EFFORT_BY_EFFORT[effort]}
    return {"type": "enabled", "budget_tokens": _BUDGET_BY_EFFORT[effort]}, None


def _will_think(capabilities: dict[str, bool], effort: str | None, thinking: dict | None) -> bool:
    if capabilities["thinking_always_on"]:
        return True
    if effort and effort != "none":
        return True
    if not effort and (capabilities["thinking_always_on"] or capabilities["thinking_on_by_default"]):
        return True
    return isinstance(thinking, dict) and thinking.get("type") in ("enabled", "adaptive")


def _default_max_tokens(model: str) -> int:
    model_id = normalize_anthropic_model_id(model)
    try:
        value = AnthropicConfig.get_config(model=model_id, custom_llm_provider="anthropic").get("max_tokens")
    except Exception:
        value = None
    return value if isinstance(value, int) else 128000


def _fit_thinking_to_max_tokens(thinking: dict | None, max_tokens: int) -> dict | None:
    if not isinstance(thinking, dict) or thinking.get("type") != "enabled":
        return thinking
    budget_tokens = thinking.get("budget_tokens")
    if not isinstance(budget_tokens, int):
        return thinking
    if max_tokens <= 1024:
        return None
    if budget_tokens >= max_tokens:
        return {**thinking, "budget_tokens": max_tokens - 1}
    return thinking


def request_params(
    req: LLMGenerationRequest,
    messages: list[dict],
    response_format: dict | None,
) -> dict:
    model = normalize_anthropic_model_id(req.model)
    capabilities = model_capabilities(model)
    effort = req.reasoning_effort if req.reasoning_effort else None
    if effort is not None and not supports_reasoning_effort(model):
        effort = None
    thinking, output_config = _reasoning_params(effort, capabilities)
    if (
        effort == "xhigh"
        and capabilities["adaptive_thinking"]
        and not supports_effort_level(model, "xhigh")
    ):
        raise ValueError(f"effort='xhigh' is not supported by this model. Got model: {req.model}")
    system, wire_messages = _request_messages(messages, model)
    if req.max_output_tokens:
        max_tokens = req.max_output_tokens
    elif isinstance(thinking, dict) and thinking.get("type") == "enabled":
        max_tokens = thinking["budget_tokens"] + _LEGACY_MAX_TOKENS_HEADROOM
    else:
        max_tokens = _default_max_tokens(model)
    thinking = _fit_thinking_to_max_tokens(thinking, max_tokens)
    params: dict = {"model": model, "messages": wire_messages}
    if system:
        params["system"] = system
    if thinking:
        params["thinking"] = thinking
    if output_config:
        params["output_config"] = output_config
    params["max_tokens"] = max_tokens
    if req.stop is not None:
        if isinstance(req.stop, str):
            params["stop_sequences"] = [req.stop]
        elif isinstance(req.stop, list) and req.stop:
            params["stop_sequences"] = list(req.stop)
    if response_format and response_format.get("type") == "json_schema":
        schema = (response_format.get("json_schema") or {}).get("schema")
        if isinstance(schema, dict):
            input_schema = {"type": "object", **schema}
        else:
            input_schema = {"type": "object", "additionalProperties": True, "properties": {}}
        tool = {"name": _RESPONSE_FORMAT_TOOL, "input_schema": input_schema}
        forced = not capabilities["forced_tool_use_unsupported"] and not _will_think(
            capabilities, effort, thinking
        )
        if not forced:
            tool["description"] = _UNFORCED_TOOL_DESCRIPTION
        params["tools"] = [tool]
        if forced:
            params["tool_choice"] = {"type": "tool", "name": _RESPONSE_FORMAT_TOOL}
    return params


def _map_finish_reason(stop_reason: str | None) -> str:
    if stop_reason in ("end_turn", "stop_sequence"):
        return "stop"
    if stop_reason in ("max_tokens", "pause_turn", "compaction", "model_context_window_exceeded"):
        return "length"
    if stop_reason == "tool_use":
        return "tool_calls"
    if stop_reason == "refusal":
        return "content_filter"
    return "stop"


def _fold_usage(usage: dict | None) -> tuple[int, int]:
    usage = usage or {}
    input_tokens = (
        (usage.get("input_tokens") or 0)
        + (usage.get("cache_creation_input_tokens") or 0)
        + (usage.get("cache_read_input_tokens") or 0)
    )
    output_tokens = usage.get("output_tokens") or 0
    return int(input_tokens), int(output_tokens)


def _response_output(response_data: dict, response_format: dict | None) -> tuple[str, str]:
    content = response_data.get("content") or []
    text_parts: list[str] = []
    tool_use_blocks: list[dict] = []
    json_tool_input = None
    has_json_tool = False
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            text_parts.append(block["text"])
        elif block.get("type") == "tool_use":
            tool_use_blocks.append(block)
            if block.get("name") == _RESPONSE_FORMAT_TOOL and not has_json_tool:
                has_json_tool = True
                json_tool_input = block.get("input", {})

    finish_reason = _map_finish_reason(response_data.get("stop_reason"))
    if response_format and response_format.get("type") == "json_schema" and has_json_tool:
        output = json.dumps(json_tool_input)
        if tool_use_blocks and all(block.get("name") == _RESPONSE_FORMAT_TOOL for block in tool_use_blocks):
            finish_reason = "stop"
        return output, finish_reason
    return "".join(text_parts), finish_reason


def _final(response_data: dict, response_format: dict | None) -> AnthropicText:
    output, finish_reason = _response_output(response_data, response_format)
    input_tokens, output_tokens = _fold_usage(response_data.get("usage"))
    return AnthropicText(
        output=output,
        finish_reason=finish_reason,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        input_cached_tokens=0,
    )


async def _client(req: LLMGenerationRequest, user: User):
    requested_credential_name = req.credential_name
    # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it off the event loop.
    resolution = await asyncio.to_thread(
        resolve_credentials,
        req.provider,
        req.credential_name,
        user,
        model=req.model,
        capability="text",
    )
    api_key = resolution.kwargs.get("api_key")
    if not resolution.uses_platform_credentials and not api_key:
        raise HTTPException(
            status_code=400,
            detail=f"BYOK credential '{requested_credential_name}' is missing an API key.",
        )
    req.credential_name = resolution.credential_name
    return build_client(api_key, resolution.kwargs.get("api_base"), GENERATION_TIMEOUT_SECONDS), api_key


def _provider_failure(req: LLMGenerationRequest, error: Exception, api_key: str | None) -> HTTPException:
    return HTTPException(
        status_code=502,
        detail=(
            f"Provider '{req.provider}' failed to complete the request for model '{req.model}'. "
            f"{readable_error(error, api_key)}"
        ),
    )


async def generate(
    req: LLMGenerationRequest,
    messages: list[dict],
    response_format: dict | None,
    user: User,
) -> AnthropicText:
    client, api_key = await _client(req, user)
    try:
        async with client:
            response = await client.messages.create(**request_params(req, messages, response_format))
    except (AnthropicError, ValueError) as error:
        raise _provider_failure(req, error, api_key) from error
    return _final(response.model_dump(mode="json"), response_format)


async def stream(
    req: LLMGenerationRequest,
    messages: list[dict],
    response_format: dict | None,
    user: User,
) -> AsyncIterator[AnthropicTextPiece]:
    client, api_key = await _client(req, user)
    schema_format = bool(response_format and response_format.get("type") == "json_schema")
    try:
        async with client:
            params = request_params(req, messages, response_format)
            params["stream"] = True
            events = await client.messages.create(**params)
            try:
                held_prose: list[str] = []
                streamed: list[str] = []
                tool_names: dict[int, str] = {}
                json_tool_called = False
                other_tool_called = False
                raw_stop_reason: str | None = None
                cumulative_usage: dict = {}
                emitted_final = False

                async for event in events:
                    payload = event if isinstance(event, dict) else event.model_dump(mode="json")
                    event_type = payload.get("type")

                    if event_type == "message_start":
                        usage = (payload.get("message") or {}).get("usage") or {}
                        for key, value in usage.items():
                            if value is not None:
                                cumulative_usage[key] = value
                    elif event_type == "content_block_start":
                        index = payload.get("index")
                        block = payload.get("content_block") or {}
                        if block.get("type") == "tool_use":
                            name = block.get("name")
                            tool_names[index] = name
                            if schema_format and name == _RESPONSE_FORMAT_TOOL:
                                json_tool_called = True
                                held_prose.clear()
                            else:
                                other_tool_called = True
                                if held_prose:
                                    text = "".join(held_prose)
                                    held_prose.clear()
                                    if text:
                                        streamed.append(text)
                                        yield AnthropicTextPiece(text=text)
                        elif block.get("type") == "text":
                            text = block.get("text") or ""
                            if text:
                                if schema_format:
                                    if not json_tool_called:
                                        held_prose.append(text)
                                else:
                                    streamed.append(text)
                                    yield AnthropicTextPiece(text=text)
                    elif event_type == "content_block_delta":
                        delta = payload.get("delta") or {}
                        kind = delta.get("type")
                        if kind == "text_delta":
                            text = delta.get("text", "")
                            if not isinstance(text, str) or not text:
                                continue
                            if schema_format:
                                if not json_tool_called:
                                    held_prose.append(text)
                            else:
                                streamed.append(text)
                                yield AnthropicTextPiece(text=text)
                        elif kind == "input_json_delta":
                            index = payload.get("index")
                            name = tool_names.get(index, _RESPONSE_FORMAT_TOOL)
                            if schema_format and name == _RESPONSE_FORMAT_TOOL:
                                if not json_tool_called:
                                    json_tool_called = True
                                    held_prose.clear()
                                partial = delta.get("partial_json", "")
                                if isinstance(partial, str) and partial:
                                    streamed.append(partial)
                                    yield AnthropicTextPiece(text=partial)
                    elif event_type == "message_delta":
                        delta = payload.get("delta") or {}
                        raw_stop_reason = delta.get("stop_reason")
                        usage = payload.get("usage") or {}
                        for key, value in usage.items():
                            if value is not None:
                                cumulative_usage[key] = value
                        if schema_format:
                            if json_tool_called:
                                held_prose.clear()
                            elif held_prose:
                                text = "".join(held_prose)
                                held_prose.clear()
                                if text:
                                    streamed.append(text)
                                    yield AnthropicTextPiece(text=text)
                    elif event_type == "message_stop":
                        if schema_format and not json_tool_called and held_prose:
                            text = "".join(held_prose)
                            held_prose.clear()
                            if text:
                                streamed.append(text)
                                yield AnthropicTextPiece(text=text)
                        finish_reason = _map_finish_reason(raw_stop_reason)
                        if (
                            schema_format
                            and json_tool_called
                            and not other_tool_called
                            and finish_reason == "tool_calls"
                        ):
                            finish_reason = "stop"
                        input_tokens, output_tokens = _fold_usage(cumulative_usage)
                        yield AnthropicTextPiece(
                            final=AnthropicText(
                                output="".join(streamed),
                                finish_reason=finish_reason,
                                input_tokens=input_tokens,
                                output_tokens=output_tokens,
                                input_cached_tokens=0,
                            )
                        )
                        emitted_final = True
                        break

                if not emitted_final:
                    if schema_format and not json_tool_called and held_prose:
                        text = "".join(held_prose)
                        held_prose.clear()
                        if text:
                            streamed.append(text)
                            yield AnthropicTextPiece(text=text)
                    finish_reason = _map_finish_reason(raw_stop_reason)
                    if (
                        schema_format
                        and json_tool_called
                        and not other_tool_called
                        and finish_reason == "tool_calls"
                    ):
                        finish_reason = "stop"
                    input_tokens, output_tokens = _fold_usage(cumulative_usage)
                    yield AnthropicTextPiece(
                        final=AnthropicText(
                            output="".join(streamed),
                            finish_reason=finish_reason,
                            input_tokens=input_tokens,
                            output_tokens=output_tokens,
                            input_cached_tokens=0,
                        )
                    )
            finally:
                await events.close()
    except (AnthropicError, ValueError) as error:
        raise _provider_failure(req, error, api_key) from error
