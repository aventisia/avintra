"""JSON mode and structured output for the Text AI tool loop."""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException
from jsonschema import SchemaError
from jsonschema.validators import validator_for
from langchain_core.messages import BaseMessage, SystemMessage

from app.features.litellm.core.provider_registry import normalize_provider
from app.features.llm_providers.llm_providers_schemas import LLMRequest


def with_json_instruction(messages: list[BaseMessage]) -> list[BaseMessage]:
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


def bind_json_output(model, provider: str, *, base_model: Any = None, has_tools: bool = False):
    kwargs = _json_output_bind_kwargs(
        base_model or model, provider, has_tools=has_tools
    )
    return model.bind(**kwargs) if kwargs else model


def parse_json_schema(request: LLMRequest) -> dict | None:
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


def build_structured_model(model: Any, provider: str, schema: dict[str, Any]) -> Any:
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
