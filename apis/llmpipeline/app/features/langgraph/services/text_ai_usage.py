"""Token usage of one model call in the Text AI tool loop."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import BaseMessage

from app.features.litellm.core.provider_registry import normalize_provider


def _safe_int(value: Any) -> int:
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def usage_totals(message: BaseMessage, provider: str) -> tuple[int, int, int, int, int]:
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
