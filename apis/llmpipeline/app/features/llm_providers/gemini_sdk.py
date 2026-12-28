# Gemini adapter: the one place that builds the official Gemini client and reads its responses.
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import HTTPException
from google import genai
from google.genai import types
from google.genai.errors import APIError as GoogleAPIError

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import resolve_credentials
from app.features.llm_providers.llm_providers_utils import extract_error_message
from app.utils.errors import one_line, redact_secrets

GENERATION_TIMEOUT_SECONDS = 600.0
EMBEDDING_TIMEOUT_SECONDS = 300.0
DEFAULT_API_VERSION = "v1beta"
_API_VERSIONS = ("v1beta", "v1alpha", "v1")
_SCHEMA_KEYS = (
    set(types.Schema.model_fields)
    | {field.alias for field in types.Schema.model_fields.values() if field.alias}
    | {"$defs", "$ref"}
)


def split_base_url(api_base: str | None) -> tuple[str, str]:
    base = ((api_base or "").strip() or (settings.GEMINI_API_URL or "").strip()).rstrip("/")
    for version in _API_VERSIONS:
        suffix = f"/{version}"
        if base.endswith(suffix):
            return base[: -len(suffix)].rstrip("/"), version
    return base, DEFAULT_API_VERSION


def build_client(api_key: str | None, base_url: str | None, timeout: float) -> genai.Client:
    key = (api_key or "").strip()
    if not key:
        raise ValueError("Gemini API key is not configured.")
    base, api_version = split_base_url(base_url)
    if not base:
        raise ValueError("Gemini API URL is not configured.")
    # IMPORTANT NOTE: the SDK follows redirects by default, which would forward the customer's key to another address.
    # IMPORTANT NOTE: a fresh client per request, closed with close_client, keeps one tenant's cookies and connections out of another's call.
    http_client = httpx.AsyncClient(follow_redirects=False, timeout=timeout)
    client = genai.Client(
        api_key=key,
        vertexai=False,
        http_options=types.HttpOptions(
            base_url=base,
            api_version=api_version,
            timeout=int(timeout * 1000),
            httpx_async_client=http_client,
        ),
    )
    setattr(client, "_gemini_http_client", http_client)
    return client


def validate_byok_credentials(api_key: str | None, api_base: str | None) -> tuple[str, str]:
    key = (api_key or "").strip()
    base = (api_base or "").strip()
    if not key or not base:
        raise HTTPException(status_code=400, detail="Invalid BYOK credentials")
    return key, base


async def resolve_client(
    provider: str,
    credential_name: str | None,
    user: User,
    *,
    model: str,
    capability: str,
    timeout: float,
) -> tuple[genai.Client, str | None, str | None]:
    # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it off the event loop.
    resolution = await asyncio.to_thread(
        resolve_credentials,
        provider,
        credential_name,
        user,
        model=model,
        capability=capability,
    )
    api_key = resolution.kwargs.get("api_key")
    api_base = resolution.kwargs.get("api_base")
    if not resolution.uses_platform_credentials:
        api_key, api_base = validate_byok_credentials(api_key, api_base)
    return build_client(api_key, api_base, timeout), api_key, resolution.credential_name


async def close_client(client) -> None:
    try:
        aio = getattr(client, "aio", None)
        aclose = getattr(aio, "aclose", None)
        if callable(aclose):
            await aclose()
    finally:
        try:
            close = getattr(client, "close", None)
            if callable(close):
                close()
        finally:
            http_client = getattr(client, "_gemini_http_client", None)
            if http_client is not None:
                await http_client.aclose()


def readable_error(error: Exception, api_key: str | None) -> str:
    message = extract_error_message(error)
    if isinstance(error, GoogleAPIError) and getattr(error, "response", None) is None:
        detail = getattr(error, "message", None)
        if isinstance(detail, str) and detail.strip():
            message = detail
    return one_line(redact_secrets(message, api_key))


def inline_data_part(uri: str | None, mime_type: str | None = None) -> types.Part | None:
    if not uri:
        return None
    if uri.startswith("data:"):
        header, separator, payload = uri.partition(",")
        if not separator:
            return None
        header_mime = header[len("data:"):].split(";", 1)[0].strip()
        mime = mime_type or header_mime or "application/octet-stream"
        try:
            raw = base64.b64decode(payload)
        except Exception:
            return None
        return types.Part.from_bytes(data=raw, mime_type=mime)
    if uri.startswith(("http://", "https://")):
        return types.Part.from_uri(file_uri=uri, mime_type=mime_type)
    return None


def _image_url(block: dict) -> str | None:
    image = block.get("image_url")
    if isinstance(image, dict):
        image = image.get("url")
    return image if isinstance(image, str) and image else None


def parts_from_content(content: Any) -> list[types.Part]:
    if isinstance(content, str):
        return [types.Part.from_text(text=content)]
    if not isinstance(content, list):
        return []
    parts: list[types.Part] = []
    for block in content:
        if isinstance(block, str):
            parts.append(types.Part.from_text(text=block))
            continue
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind == "text":
            text = block.get("text")
            if text is not None:
                parts.append(types.Part.from_text(text=str(text)))
        elif kind == "image_url":
            part = inline_data_part(_image_url(block))
            if part is not None:
                parts.append(part)
        elif kind == "file":
            file = block.get("file") if isinstance(block.get("file"), dict) else {}
            part = inline_data_part(file.get("file_data"), file.get("format"))
            if part is not None:
                parts.append(part)
    return parts


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    texts: list[str] = []
    for block in content:
        if isinstance(block, str):
            texts.append(block)
        elif isinstance(block, dict) and block.get("type") in (None, "text", "input_text", "output_text"):
            text = block.get("text")
            if isinstance(text, str):
                texts.append(text)
    return "\n".join(texts)


def contents_from_messages(messages: list[dict]) -> tuple[list[types.Content], str | None]:
    system_texts: list[str] = []
    contents: list[types.Content] = []
    for message in messages:
        role = str(message.get("role") or "user").lower()
        content = message.get("content")
        if role in ("system", "developer"):
            text = _content_text(content)
            if text:
                system_texts.append(text)
            continue
        parts = parts_from_content(content)
        if not parts:
            continue
        contents.append(
            types.Content(
                role="model" if role in ("assistant", "model") else "user",
                parts=parts,
            )
        )
    instruction = "\n\n".join(system_texts) or None
    return contents, instruction


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _first(obj: Any, names: tuple[str, ...]) -> Any:
    for name in names:
        value = _get(obj, name)
        if value is not None:
            return value
    return None


def _read_int(obj: Any, names: tuple[str, ...]) -> int:
    value = _first(obj, names)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


@dataclass(frozen=True)
class GeminiUsage:
    input_tokens: int = 0
    candidate_tokens: int = 0
    cached_tokens: int = 0
    thoughts_tokens: int = 0
    total_tokens: int = 0
    tool_use_tokens: int = 0

    @classmethod
    def from_metadata(cls, metadata: Any) -> "GeminiUsage":
        if metadata is None:
            return cls()
        return cls(
            input_tokens=_read_int(metadata, ("prompt_token_count", "promptTokenCount")),
            candidate_tokens=_read_int(metadata, ("candidates_token_count", "candidatesTokenCount")),
            cached_tokens=_read_int(metadata, ("cached_content_token_count", "cachedContentTokenCount")),
            thoughts_tokens=_read_int(
                metadata,
                ("thoughts_token_count", "thoughtsTokenCount", "thought_token_count", "thoughtTokenCount"),
            ),
            total_tokens=_read_int(metadata, ("total_token_count", "totalTokenCount")),
            tool_use_tokens=_read_int(metadata, ("tool_use_prompt_token_count", "toolUsePromptTokenCount")),
        )

    @property
    def v2_output_tokens(self) -> int:
        non_thinking = self.input_tokens + self.candidate_tokens + self.tool_use_tokens
        if non_thinking == self.total_tokens:
            return self.candidate_tokens
        return self.candidate_tokens + self.thoughts_tokens


def usage_from_response(response: Any) -> GeminiUsage | None:
    metadata = _first(response, ("usage_metadata", "usageMetadata"))
    if metadata is None:
        return None
    return GeminiUsage.from_metadata(metadata)


def response_text(response: Any) -> str:
    candidates = _get(response, "candidates") or []
    if not candidates:
        return ""
    content = _get(candidates[0], "content")
    parts = _get(content, "parts") or []
    texts: list[str] = []
    for part in parts:
        if _get(part, "thought"):
            continue
        text = _get(part, "text")
        if text:
            texts.append(str(text))
    return "".join(texts)


def finish_reason_of(response: Any) -> str:
    candidates = _get(response, "candidates") or []
    if not candidates:
        return ""
    reason = _first(candidates[0], ("finish_reason", "finishReason"))
    if not reason:
        return ""
    value = getattr(reason, "value", reason)
    return str(value) if value else ""


def _prompt_feedback(response: Any) -> Any:
    return _first(response, ("prompt_feedback", "promptFeedback"))


def is_blocked_prompt(response: Any) -> bool:
    feedback = _prompt_feedback(response)
    if feedback is None:
        return False
    reason = _first(feedback, ("block_reason", "blockReason"))
    if reason:
        return True
    return bool(_first(feedback, ("block_reason_message", "blockReasonMessage")))


def blocked_prompt_message(response: Any) -> str | None:
    feedback = _prompt_feedback(response)
    if feedback is None:
        return None
    message = _first(feedback, ("block_reason_message", "blockReasonMessage"))
    if isinstance(message, str) and message.strip():
        return one_line(message)
    reason = _first(feedback, ("block_reason", "blockReason"))
    if reason is None:
        return None
    value = getattr(reason, "value", reason)
    if value:
        return f"The prompt was blocked by Gemini ({value})."
    return None


def embedding_vectors(response: Any) -> list[list[float]]:
    embeddings = _get(response, "embeddings") or []
    vectors: list[list[float]] = []
    for item in embeddings:
        values = _get(item, "values") or []
        vectors.append(list(values))
    return vectors


def embedding_contents(texts: list[str]) -> list[types.Content]:
    return [
        types.Content(role="user", parts=[types.Part.from_text(text=text)])
        for text in texts
    ]


def sanitize_response_schema(schema: Any) -> Any:
    if not isinstance(schema, dict):
        return schema
    cleaned: dict = {}
    for key, value in schema.items():
        if key not in _SCHEMA_KEYS:
            continue
        if key == "properties" or key in ("$defs", "defs"):
            if isinstance(value, dict):
                cleaned[key] = {name: sanitize_response_schema(child) for name, child in value.items()}
        elif key in ("items", "additionalProperties", "additional_properties"):
            cleaned[key] = sanitize_response_schema(value) if isinstance(value, dict) else value
        elif key in ("anyOf", "any_of"):
            if isinstance(value, list):
                cleaned[key] = [sanitize_response_schema(item) for item in value]
        elif key == "enum":
            if isinstance(value, list) and all(isinstance(item, str) for item in value):
                cleaned[key] = value
        else:
            cleaned[key] = value
    schema_type = cleaned.get("type")
    if isinstance(schema_type, list):
        names = [str(item) for item in schema_type if item is not None]
        non_null = [item for item in names if item.lower() != "null"]
        allows_null = len(non_null) != len(names)
        cleaned.pop("type", None)
        if len(non_null) == 1:
            cleaned["type"] = non_null[0]
        elif non_null:
            branches = [{"type": item} for item in non_null]
            if isinstance(cleaned.get("anyOf"), list):
                cleaned["anyOf"].extend(branches)
            elif isinstance(cleaned.get("any_of"), list):
                cleaned["any_of"].extend(branches)
            else:
                cleaned["anyOf"] = branches
        if allows_null:
            cleaned["nullable"] = True
    return cleaned
