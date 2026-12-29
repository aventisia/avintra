"""Provider finish reasons and the run status they stand for."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import BaseMessage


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


def finish_reason_of(message: BaseMessage) -> str | None:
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


def status_for_finish_reason(reason: str | None) -> str:
    mapped = _map_finish_reason(reason, keep_normalized_other=True) or reason
    if mapped in ("length", "pause_turn", "context_exceeded"):
        return "incomplete"
    if mapped in ("content_filter", "refusal", "error"):
        return "failed"
    return "completed"
