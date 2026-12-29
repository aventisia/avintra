# Anthropic adapter: the one place that builds the official Anthropic client for text generation.
from __future__ import annotations

import re

from anthropic import APIStatusError, AsyncAnthropic, DefaultAsyncHttpxClient

from app.core.config import settings
from app.features.llm_providers.llm_providers_utils import MAX_ERROR_MESSAGE_CHARS, extract_error_message
from app.utils.errors import one_line, redact_secrets

GENERATION_TIMEOUT_SECONDS = 600.0

# IMPORTANT NOTE: the model catalog stores OpenRouter-style IDs ("anthropic/claude-4.5-haiku-20251001"),
# but the direct Anthropic API only accepts "claude-haiku-4-5-20251001". Sending the catalog form returns 404.
_CATALOG_MODEL_ID = re.compile(
    r"^claude-(?:(\d+)\.(\d+)-(opus|sonnet|haiku)|(opus|sonnet|haiku)-(\d+)\.(\d+))(-\d{8})?$"
)


def normalize_anthropic_base_url(base_url: str | None) -> str:
    """Return the base URL without a trailing /v1, because the SDK appends /v1/messages itself."""
    raw = (base_url or "").strip() or settings.CLAUDE_API_URL.strip() or "https://api.anthropic.com"
    base = raw.rstrip("/")
    if base.endswith("/v1/messages"):
        base = base[: -len("/v1/messages")]
    elif base.endswith("/v1"):
        base = base[: -len("/v1")]
    return base.rstrip("/") or raw.rstrip("/")


def normalize_anthropic_model_id(model: str) -> str:
    """Return the direct Anthropic API model ID for a catalog or API model ID."""
    model_id = (model or "").strip()
    if model_id.lower().startswith("anthropic/"):
        model_id = model_id[len("anthropic/"):]

    match = _CATALOG_MODEL_ID.match(model_id)
    if not match:
        return model_id

    if match.group(3):
        major, minor, family = match.group(1), match.group(2), match.group(3)
    else:
        family, major, minor = match.group(4), match.group(5), match.group(6)

    date_suffix = match.group(7) or ""
    return f"claude-{family}-{major}-{minor}{date_suffix}"


def build_client(
    api_key: str | None,
    base_url: str | None = None,
    timeout: float = GENERATION_TIMEOUT_SECONDS,
    http_client=None,
    anthropic_version: str | None = None,
) -> AsyncAnthropic:
    """Build the Anthropic client for one request with the caller's key."""
    # IMPORTANT NOTE: retries stay off; a retry would repeat a billed request.
    # IMPORTANT NOTE: the stored URL receives the customer's key, so a redirect must never forward it to another address.
    # IMPORTANT NOTE: explicit key and base URL keep the SDK from falling back to platform environment variables.
    return AsyncAnthropic(
        api_key=api_key or "",
        base_url=normalize_anthropic_base_url(base_url),
        timeout=timeout,
        max_retries=0,
        http_client=http_client or DefaultAsyncHttpxClient(follow_redirects=False),
        default_headers={"anthropic-version": anthropic_version or settings.CLAUDE_VERSION},
    )


def _stream_error_message(error: APIStatusError) -> str:
    detail = error.body.get("error") if isinstance(error.body, dict) else None
    message = detail.get("message") if isinstance(detail, dict) else None
    if isinstance(message, str) and message.strip() and len(message) <= MAX_ERROR_MESSAGE_CHARS:
        return message
    return "The provider reported an error while answering."


def readable_error(error: Exception, api_key: str | None) -> str:
    """Return a one-line provider error message with the API key hidden."""
    # IMPORTANT NOTE: an error sent mid-answer keeps HTTP status 200, and its text is only in the event body.
    if isinstance(error, APIStatusError) and error.status_code == 200:
        message = _stream_error_message(error)
    else:
        message = extract_error_message(error)
    return one_line(redact_secrets(message, api_key))


def split_data_uri(value: str) -> tuple[str, str]:
    """Split a data URI or bare base64 string into MIME type and payload."""
    if value.startswith("data:"):
        header, _, payload = value.partition(",")
        mime = header[len("data:"):].split(";", 1)[0] or "application/octet-stream"
        return mime, payload
    return "application/octet-stream", value


def model_capabilities(model: str) -> dict[str, bool]:
    """Return the thinking and message features the model supports."""
    from litellm.llms.anthropic.common_utils import AnthropicModelInfo
    from litellm.utils import supports_mid_conversation_system

    model_id = normalize_anthropic_model_id(model)
    if not model_id:
        return {
            "adaptive_thinking": False,
            "forced_tool_use_unsupported": False,
            "between_tools_thinking": False,
            "thinking_always_on": False,
            "thinking_on_by_default": False,
            "mid_conversation_system": False,
        }
    return {
        "adaptive_thinking": AnthropicModelInfo.supports_model_capability(
            model_id, "supports_adaptive_thinking", "anthropic"
        ),
        "forced_tool_use_unsupported": AnthropicModelInfo.forced_tool_use_unsupported(model_id),
        "between_tools_thinking": AnthropicModelInfo.supports_model_capability(
            model_id, "supports_between_tools_thinking", "anthropic"
        ),
        "thinking_always_on": AnthropicModelInfo.supports_model_capability(
            model_id, "thinking_always_on", "anthropic"
        ),
        "thinking_on_by_default": AnthropicModelInfo.supports_model_capability(
            model_id, "thinking_on_by_default", "anthropic"
        ),
        "mid_conversation_system": supports_mid_conversation_system(model_id, "anthropic"),
    }


def supports_reasoning_effort(model: str) -> bool:
    """Return whether the model accepts a reasoning effort."""
    from litellm.utils import get_supported_openai_params

    model_id = normalize_anthropic_model_id(model)
    if not model_id:
        return False
    try:
        supported = get_supported_openai_params(model=model_id, custom_llm_provider="anthropic")
    except Exception:
        return False
    return isinstance(supported, list) and "reasoning_effort" in supported


def supports_effort_level(model: str, level: str) -> bool:
    """Return whether the model accepts this effort level."""
    from litellm.llms.anthropic.common_utils import AnthropicModelInfo

    model_id = normalize_anthropic_model_id(model)
    if not model_id:
        return False
    return AnthropicModelInfo.supports_model_capability(
        model_id, f"supports_{level}_reasoning_effort", "anthropic"
    )
