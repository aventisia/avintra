# OpenAI text generation for the v2 route, served by the official OpenAI library's Responses API.
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import AsyncIterator

from fastapi import HTTPException
from app.features.auth.authenticated_user import User
from openai import OpenAIError

from app.features.llm_providers.openai_sdk import GENERATION_TIMEOUT_SECONDS, build_client, finish_reason_of, readable_error
from ..core.credentials import resolve_credentials
from ..core.schemas import LLMGenerationRequest

_REASONING_MODEL_PREFIXES = ("gpt-5", "o1", "o3", "o4")


@dataclass
class OpenAIText:
    output: str
    finish_reason: str
    input_tokens: int
    output_tokens: int


@dataclass
class OpenAITextPiece:
    text: str = ""
    final: OpenAIText | None = None


def _content_blocks(content, role: str) -> list[dict]:
    text_type = "output_text" if role == "assistant" else "input_text"
    blocks = []
    for block in content:
        kind = block.get("type")
        if kind == "text":
            blocks.append({"type": text_type, "text": block.get("text", "")})
        elif kind == "image_url":
            blocks.append({"type": "input_image", "image_url": block["image_url"]["url"]})
        elif kind == "file":
            file = block["file"]
            blocks.append({"type": "input_file", "filename": file["filename"], "file_data": file["file_data"]})
    return blocks


def responses_input(messages: list[dict]) -> list[dict]:
    items = []
    for message in messages:
        role = "assistant" if message["role"] == "model" else message["role"]
        content = message["content"]
        items.append({"role": role, "content": _content_blocks(content, role) if isinstance(content, list) else content})
    return items


def _text_format(response_format: dict | None) -> dict | None:
    if response_format is None:
        return None
    if response_format["type"] == "json_schema":
        # IMPORTANT NOTE: the Responses API treats a schema as strict unless told otherwise, and strict rejects schemas without additionalProperties false that worked before.
        return {"format": {"type": "json_schema", "name": "response", "schema": response_format["json_schema"]["schema"], "strict": False}}
    return {"format": {"type": "json_object"}}


def _request_kwargs(req: LLMGenerationRequest, messages: list[dict], response_format: dict | None) -> dict:
    kwargs: dict = {"model": req.model, "input": responses_input(messages), "store": False}
    # IMPORTANT NOTE: OpenAI reasoning models reject temperature and top_p, which LiteLLM used to drop for them.
    if req.model.lower().startswith(_REASONING_MODEL_PREFIXES):
        if req.reasoning_effort:
            kwargs["reasoning"] = {"effort": req.reasoning_effort}
    else:
        kwargs["temperature"] = 1.0 if req.temperature is None else req.temperature
        if req.top_p is not None and req.top_p < 1.0:
            kwargs["top_p"] = req.top_p
    if req.max_output_tokens:
        kwargs["max_output_tokens"] = req.max_output_tokens
    text_format = _text_format(response_format)
    if text_format:
        kwargs["text"] = text_format
    return kwargs


async def _client(req: LLMGenerationRequest, user: User):
    # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it off the event loop.
    resolution = await asyncio.to_thread(resolve_credentials, req.provider, req.credential_name, user)
    # Carry the resolved vault credential name for BYOK usage attribution.
    req.credential_name = resolution.credential_name
    api_key = resolution.kwargs.get("api_key")
    return build_client(api_key, resolution.kwargs.get("api_base"), GENERATION_TIMEOUT_SECONDS), api_key


def _final(response_data: dict) -> OpenAIText:
    usage = response_data.get("usage") or {}
    return OpenAIText(
        output=output_text(response_data),
        finish_reason=finish_reason_of(response_data),
        input_tokens=usage.get("input_tokens", 0) or 0,
        output_tokens=usage.get("output_tokens", 0) or 0,
    )


def output_text(response_data: dict) -> str:
    for item in response_data.get("output") or []:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    return part.get("text", "")
    return ""


def _raise_if_failed(response_data: dict) -> None:
    if response_data.get("status") == "failed":
        message = (response_data.get("error") or {}).get("message") or "The model could not complete the request."
        raise HTTPException(status_code=502, detail=message)


def _provider_failure(req: LLMGenerationRequest, error: OpenAIError, api_key: str | None) -> HTTPException:
    return HTTPException(
        status_code=502,
        detail=f"Provider '{req.provider}' failed to complete the request for model '{req.model}'. {readable_error(error, api_key)}",
    )


async def generate(req: LLMGenerationRequest, messages: list[dict], response_format: dict | None, user: User) -> OpenAIText:
    client, api_key = await _client(req, user)
    try:
        async with client:
            response = await client.responses.create(**_request_kwargs(req, messages, response_format))
    except OpenAIError as error:
        raise _provider_failure(req, error, api_key) from error
    response_data = response.model_dump(mode="json")
    _raise_if_failed(response_data)
    return _final(response_data)


async def stream(req: LLMGenerationRequest, messages: list[dict], response_format: dict | None, user: User) -> AsyncIterator[OpenAITextPiece]:
    client, api_key = await _client(req, user)
    try:
        async with client:
            events = await client.responses.create(stream=True, **_request_kwargs(req, messages, response_format))
            try:
                async for event in events:
                    if event.type == "response.output_text.delta":
                        yield OpenAITextPiece(text=event.delta)
                    elif event.type in ("response.completed", "response.incomplete", "response.failed"):
                        response_data = event.response.model_dump(mode="json")
                        _raise_if_failed(response_data)
                        yield OpenAITextPiece(final=_final(response_data))
            finally:
                await events.close()
    except OpenAIError as error:
        raise _provider_failure(req, error, api_key) from error
