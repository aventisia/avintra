# Gemini text generation for the v2 route, served by the official google-genai library.
from __future__ import annotations

import re
from contextlib import aclosing
from dataclasses import dataclass
from typing import AsyncIterator

from fastapi import HTTPException
from google.genai import types
from litellm.utils import is_explicitly_disabled_factory

from app.features.auth.authenticated_user import User
from app.features.llm_providers.gemini_sdk import (
    GENERATION_TIMEOUT_SECONDS,
    GeminiUsage,
    close_client,
    contents_from_messages,
    finish_reason_of,
    is_blocked_prompt,
    readable_error,
    resolve_client,
    response_text,
    sanitize_response_schema,
    usage_from_response,
)
from ..core.schemas import LLMGenerationRequest

_FINISH_REASON_MAP = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "content_filter",
    "RECITATION": "content_filter",
    "LANGUAGE": "content_filter",
    "BLOCKLIST": "content_filter",
    "PROHIBITED_CONTENT": "content_filter",
    "SPII": "content_filter",
    "IMAGE_SAFETY": "content_filter",
    "IMAGE_PROHIBITED_CONTENT": "content_filter",
    "IMAGE_RECITATION": "content_filter",
    "IMAGE_OTHER": "content_filter",
    "NO_IMAGE": "content_filter",
    "OTHER": "content_filter",
    "ESCALATION": "content_filter",
    "CONTINUATION": "length",
    "MALFORMED_FUNCTION_CALL": "stop",
    "UNEXPECTED_TOOL_CALL": "stop",
    "TOO_MANY_TOOL_CALLS": "stop",
    "MISSING_THOUGHT_SIGNATURE": "stop",
    "MALFORMED_RESPONSE": "stop",
    "FINISH_REASON_UNSPECIFIED": "stop",
}
_JSON_SCHEMA_MODEL = re.compile(r"gemini-(?:[2-9]|[1-9]\d+)(?:\.|-)")
_PRE_GEMINI_3_FORMS = re.compile(r"^gemini-(?:[12](?:\.\d+)?|exp|(?:pro|flash)(?!-(?:lite-)?latest$))(?:-|$)")


@dataclass
class GeminiText:
    output: str
    finish_reason: str
    input_tokens: int
    output_tokens: int
    input_cached_tokens: int = 0


@dataclass
class GeminiTextPiece:
    text: str = ""
    final: GeminiText | None = None


def _strip_strict(value):
    if isinstance(value, dict):
        return {key: _strip_strict(child) for key, child in value.items() if key != "strict"}
    if isinstance(value, list):
        return [_strip_strict(item) for item in value]
    return value


def _remove_additional_properties(value):
    if isinstance(value, dict):
        return {
            key: _remove_additional_properties(child)
            for key, child in value.items()
            if not (key == "additionalProperties" and child is False)
        }
    if isinstance(value, list):
        return [_remove_additional_properties(item) for item in value]
    return value


def _supports_response_json_schema(model: str) -> bool:
    return bool(_JSON_SCHEMA_MODEL.search(model.lower()))


def _response_format_kwargs(response_format: dict | None, model: str) -> dict:
    if not response_format:
        return {}
    if response_format.get("type") == "json_schema":
        schema = (response_format.get("json_schema") or {}).get("schema")
        if not isinstance(schema, dict) or not schema:
            return {"response_mime_type": "application/json"}
        schema = _strip_strict(schema)
        if _supports_response_json_schema(model):
            return {"response_mime_type": "application/json", "response_json_schema": schema}
        return {
            "response_mime_type": "application/json",
            "response_schema": sanitize_response_schema(_remove_additional_properties(schema)),
        }
    return {"response_mime_type": "application/json"}


def _is_gemini_3_or_newer(model: str) -> bool:
    model_name = model.split("/")[-1].lower()
    is_fine_tuned = model_name.isdigit() or (
        model.startswith("gemini/") and not model_name.startswith("gemini-")
    )
    if not model_name or is_fine_tuned or model_name.startswith("gemma-"):
        return False
    if _PRE_GEMINI_3_FORMS.match(model_name):
        return False
    return True


def _thinking_config(model: str, effort: str) -> types.ThinkingConfig:
    if _is_gemini_3_or_newer(model):
        supports_minimal = "flash" in model.lower() and not is_explicitly_disabled_factory(
            model=model,
            custom_llm_provider=None,
            key="supports_minimal_reasoning_effort",
        )
        include_thoughts = effort not in ("disable", "none")
        if effort == "minimal":
            level = "minimal" if supports_minimal else "low"
        elif effort == "low":
            level = "low"
        elif effort == "medium":
            level = "medium"
        elif effort == "high":
            level = "high"
        elif effort in ("disable", "none"):
            level = "minimal" if supports_minimal else "low"
            include_thoughts = False
        else:
            raise ValueError(f"Invalid reasoning_effort: {effort!r}")
        return types.ThinkingConfig(thinking_level=level, include_thoughts=include_thoughts)

    include_thoughts = effort not in ("disable", "none")
    if effort == "minimal":
        lowered = model.lower()
        if "gemini-2.5-flash-lite" in lowered:
            budget = 512
        elif "gemini-2.5-pro" in lowered:
            budget = 128
        elif "gemini-2.5-flash" in lowered:
            budget = 1
        else:
            budget = 128
    elif effort == "low":
        budget = 1024
    elif effort == "medium":
        budget = 2048
    elif effort == "high":
        budget = 4096
    elif effort in ("disable", "none"):
        budget = 0
        include_thoughts = False
    else:
        raise ValueError(f"Invalid reasoning_effort: {effort!r}")
    return types.ThinkingConfig(thinking_budget=budget, include_thoughts=include_thoughts)


def _request_config(
    req: LLMGenerationRequest,
    messages: list[dict],
    response_format: dict | None,
) -> tuple[list[types.Content], types.GenerateContentConfig]:
    contents, system_instruction = contents_from_messages(messages)
    if not contents:
        # IMPORTANT NOTE: Gemini rejects a request without contents, so a system-only one carries a blank user turn, as LiteLLM did.
        contents = [types.Content(role="user", parts=[types.Part.from_text(text=" ")])]
    # IMPORTANT NOTE: the SDK follows continuation tokens in extra billed calls by default; prior code made one call.
    kwargs: dict = {"automatic_continuation": False}
    if system_instruction:
        kwargs["system_instruction"] = system_instruction
    if req.max_output_tokens:
        kwargs["max_output_tokens"] = req.max_output_tokens
    if req.stop is not None:
        kwargs["stop_sequences"] = [req.stop] if isinstance(req.stop, str) else list(req.stop)
    if req.seed is not None:
        kwargs["seed"] = req.seed
    if req.reasoning_effort:
        kwargs["thinking_config"] = _thinking_config(req.model, req.reasoning_effort)
    kwargs.update(_response_format_kwargs(response_format, req.model))
    return contents, types.GenerateContentConfig(**kwargs)


async def _client(req: LLMGenerationRequest, user: User):
    client, api_key, credential_name = await resolve_client(
        req.provider,
        req.credential_name,
        user,
        model=req.model,
        capability="text",
        timeout=GENERATION_TIMEOUT_SECONDS,
    )
    req.credential_name = credential_name
    return client, api_key


def _v2_finish_reason(response) -> str:
    raw = finish_reason_of(response)
    if raw:
        return _FINISH_REASON_MAP.get(raw.upper(), "stop")
    if is_blocked_prompt(response):
        return "content_filter"
    return "stop"


def _final(response) -> GeminiText:
    usage = usage_from_response(response) or GeminiUsage()
    return GeminiText(
        output=response_text(response),
        finish_reason=_v2_finish_reason(response),
        input_tokens=usage.input_tokens,
        output_tokens=usage.v2_output_tokens,
        input_cached_tokens=usage.cached_tokens,
    )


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
) -> GeminiText:
    client = None
    api_key = None
    try:
        client, api_key = await _client(req, user)
        contents, config = _request_config(req, messages, response_format)
        response = await client.aio.models.generate_content(
            model=req.model,
            contents=contents,
            config=config,
        )
    except HTTPException:
        raise
    except Exception as error:
        raise _provider_failure(req, error, api_key) from error
    finally:
        if client is not None:
            await close_client(client)
    return _final(response)


async def stream(
    req: LLMGenerationRequest,
    messages: list[dict],
    response_format: dict | None,
    user: User,
) -> AsyncIterator[GeminiTextPiece]:
    client = None
    api_key = None
    try:
        client, api_key = await _client(req, user)
        contents, config = _request_config(req, messages, response_format)
        stream_handle = await client.aio.models.generate_content_stream(
            model=req.model,
            contents=contents,
            config=config,
        )
        texts: list[str] = []
        usage = GeminiUsage()
        raw_finish_reason = ""
        blocked = False
        try:
            async with aclosing(stream_handle):
                async for chunk in stream_handle:
                    if is_blocked_prompt(chunk):
                        blocked = True
                    chunk_usage = usage_from_response(chunk)
                    if chunk_usage is not None:
                        usage = chunk_usage
                    reason = finish_reason_of(chunk)
                    if reason:
                        raw_finish_reason = reason
                    text = response_text(chunk)
                    if text:
                        texts.append(text)
                        yield GeminiTextPiece(text=text)
        finally:
            await close_client(client)
            client = None
        if raw_finish_reason:
            finish_reason = _FINISH_REASON_MAP.get(raw_finish_reason.upper(), "stop")
        else:
            finish_reason = "content_filter" if blocked else "stop"
        final = GeminiText(
            output="".join(texts),
            finish_reason=finish_reason,
            input_tokens=usage.input_tokens,
            output_tokens=usage.v2_output_tokens,
            input_cached_tokens=usage.cached_tokens,
        )
    except HTTPException:
        raise
    except Exception as error:
        raise _provider_failure(req, error, api_key) from error
    finally:
        if client is not None:
            await close_client(client)
    yield GeminiTextPiece(final=final)
