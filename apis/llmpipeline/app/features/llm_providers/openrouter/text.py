# OpenRouter text generation for the v2 route, served by the official OpenAI library's chat completions API.
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, AsyncIterator

from fastapi import HTTPException

from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import resolve_credentials
from app.features.litellm.core.provider_registry import normalize_openrouter_model_id
from app.features.litellm.core.schemas import LLMGenerationRequest
from app.utils.errors import one_line

from .sdk import (
    GENERATION_TIMEOUT_SECONDS,
    build_client,
    raise_if_failed,
    readable_error,
    response_dict,
)

_LITELLM_FILE_KEYS = frozenset({"format", "detail", "video_metadata"})
_LITELLM_IMAGE_URL_KEYS = frozenset({"format", "video_metadata"})


@dataclass
class OpenRouterText:
    output: Any
    finish_reason: str | None
    input_tokens: int
    output_tokens: int
    input_cached_tokens: int = 0


@dataclass
class OpenRouterTextPiece:
    text: str = ""
    final: OpenRouterText | None = None


def _file_block(block: dict) -> dict:
    file = block.get("file")
    if isinstance(file, dict):
        file = {key: value for key, value in file.items() if key not in _LITELLM_FILE_KEYS}
        if file.get("file_data") is not None and file.get("filename") is None:
            file["filename"] = "my_file.pdf"
    return {**block, "file": file}


def _image_url_block(block: dict) -> dict:
    image_url = block.get("image_url")
    if isinstance(image_url, dict):
        image_url = {key: value for key, value in image_url.items() if key not in _LITELLM_IMAGE_URL_KEYS}
    elif isinstance(image_url, str):
        image_url = {"url": image_url}
    return {**block, "image_url": image_url}


def _content_blocks(content: list) -> list:
    blocks = []
    for block in content:
        if not isinstance(block, dict):
            blocks.append(block)
        elif block.get("type") == "file":
            blocks.append(_file_block(block))
        elif block.get("type") == "image_url":
            blocks.append(_image_url_block(block))
        else:
            blocks.append(dict(block))
    return blocks


def _messages(messages: list[dict]) -> list[dict]:
    converted = []
    for message in messages:
        role = "system" if message.get("role") == "developer" else message.get("role")
        content = message.get("content")
        if isinstance(content, list):
            content = _content_blocks(content) if role == "user" else [dict(block) if isinstance(block, dict) else block for block in content]
        converted.append({"role": role, "content": content})
    return converted


def _chat_kwargs(req: LLMGenerationRequest, messages: list[dict], response_format: dict | None, *, stream: bool) -> dict:
    kwargs: dict = {
        "model": normalize_openrouter_model_id(req.model),
        "messages": _messages(messages),
        "stream": stream,
    }
    if req.max_output_tokens:
        kwargs["max_tokens"] = req.max_output_tokens
    if req.stop is not None:
        kwargs["stop"] = req.stop
    if req.seed is not None:
        kwargs["seed"] = req.seed
    if req.reasoning_effort:
        kwargs["reasoning_effort"] = "xhigh" if req.reasoning_effort == "max" else req.reasoning_effort
    if response_format is not None:
        kwargs["response_format"] = response_format
    if stream:
        kwargs["stream_options"] = {"include_usage": True}
    # IMPORTANT NOTE: OpenRouter only returns usage totals when `usage.include` is set; LiteLLM always added it on this path.
    kwargs["extra_body"] = {"usage": {"include": True}}
    return kwargs


async def _client(req: LLMGenerationRequest, user: User):
    # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it off the event loop.
    resolution = await asyncio.to_thread(
        resolve_credentials,
        req.provider,
        req.credential_name,
        user,
        model=req.model,
        capability="text",
    )
    # Carry the resolved vault credential name for BYOK usage attribution.
    req.credential_name = resolution.credential_name
    api_key = resolution.kwargs.get("api_key")
    return build_client(api_key, resolution.kwargs.get("api_base"), GENERATION_TIMEOUT_SECONDS), api_key


def _usage_tokens(usage: dict | None) -> tuple[int, int]:
    usage = usage or {}
    return int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)


def _message_output(message: dict) -> Any:
    content = message.get("content")
    if content is not None:
        return content
    tool_calls = message.get("tool_calls")
    if tool_calls:
        return [
            {"id": call.get("id"), "function": (call.get("function") or {}).get("arguments")}
            for call in tool_calls
            if isinstance(call, dict)
        ]
    return ""


def _final(response_data: dict) -> OpenRouterText:
    choices = response_data.get("choices") or []
    choice = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    input_tokens, output_tokens = _usage_tokens(response_data.get("usage"))
    return OpenRouterText(
        output=_message_output(message),
        finish_reason=choice.get("finish_reason"),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        input_cached_tokens=0,
    )


def _provider_failure(req: LLMGenerationRequest, error: Exception, api_key: str | None) -> HTTPException:
    return HTTPException(
        status_code=502,
        detail=one_line(
            f"Provider '{req.provider}' failed to complete the request for model '{req.model}'. {readable_error(error, api_key)}"
        ),
    )


async def generate(req: LLMGenerationRequest, messages: list[dict], response_format: dict | None, user: User) -> OpenRouterText:
    api_key = None
    try:
        client, api_key = await _client(req, user)
        async with client:
            response = await client.chat.completions.create(
                **_chat_kwargs(req, messages, response_format, stream=False)
            )
        response_data = response_dict(response)
        raise_if_failed(response_data)
    except HTTPException:
        raise
    except Exception as error:
        raise _provider_failure(req, error, api_key) from error
    return _final(response_data)


async def stream(
    req: LLMGenerationRequest,
    messages: list[dict],
    response_format: dict | None,
    user: User,
) -> AsyncIterator[OpenRouterTextPiece]:
    api_key = None
    try:
        client, api_key = await _client(req, user)
        async with client:
            params = _chat_kwargs(req, messages, response_format, stream=True)
            events = await client.chat.completions.create(**params)
            finish_reason: str | None = None
            input_tokens = 0
            output_tokens = 0
            collected: list[str] = []
            try:
                async for event in events:
                    chunk = response_dict(event)
                    choices = chunk.get("choices") or []
                    if choices:
                        choice = choices[0] if isinstance(choices[0], dict) else {}
                        delta = (choice.get("delta") or {}).get("content")
                        if delta:
                            collected.append(delta)
                            yield OpenRouterTextPiece(text=delta)
                        finish_reason = choice.get("finish_reason") or finish_reason
                    if chunk.get("usage"):
                        input_tokens, output_tokens = _usage_tokens(chunk.get("usage"))
                yield OpenRouterTextPiece(
                    final=OpenRouterText(
                        output="".join(collected),
                        finish_reason=finish_reason,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        input_cached_tokens=0,
                    )
                )
            finally:
                await events.close()
    except HTTPException:
        raise
    except Exception as error:
        raise _provider_failure(req, error, api_key) from error
