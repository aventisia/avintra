"""Redaction state for saved voice transcript rows.

A row is written as ``pending`` when AI redaction covers its role, so no reader
shows it until the model pass stores ``redacted``. A pass that cannot run stores
``failed`` and the row stays hidden. The same patch builder serves the live
batcher, the crash recovery sweep, and the webhook's delivery-time pass.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any, Iterable, Mapping
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .policy import (
    RedactionPolicy,
    add_counts,
    redact_frames_with_values,
    redact_structure_with_values,
    redact_values,
)

STATUS_PENDING = "pending"
STATUS_REDACTED = "redacted"
STATUS_FAILED = "failed"

_HIDDEN_STATUSES = frozenset({STATUS_PENDING, STATUS_FAILED})
_SEARCH_EXCLUDED_KEYS = frozenset({"redaction", "frames", "voice_turn_timing"})
_MAX_SEARCH_TEXT_CHARS = 8000

_APPLY_UPDATE = text(
    """
    UPDATE "run_ConversationMessages"
    SET "Content" = :content,
        "Metadata" = COALESCE("Metadata", '{}'::jsonb) || CAST(:patch AS jsonb)
    WHERE "Id" = :id
      AND "ConversationId" = :conversation_id
      AND "Content" = :original
    """
)

_MARK_FAILED = text(
    """
    UPDATE "run_ConversationMessages"
    SET "Metadata" = COALESCE("Metadata", '{}'::jsonb)
        || jsonb_build_object(
            'redaction',
            COALESCE("Metadata"->'redaction', '{}'::jsonb) || CAST(:patch AS jsonb)
        )
    WHERE "Id" = :id
      AND ("Metadata"->'redaction'->>'status' IS NULL
           OR "Metadata"->'redaction'->>'status' IN ('pending', 'failed'))
    """
)


@dataclass(frozen=True)
class RedactionUpdate:
    """One row's redacted content and metadata patch, guarded by its old content."""

    id: UUID
    conversation_id: UUID
    original_content: str
    content: str
    patch: dict[str, Any]


def _redaction_block(metadata: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    if not isinstance(metadata, Mapping):
        return None
    block = metadata.get("redaction")
    return block if isinstance(block, Mapping) else None


def role_enabled(policy: RedactionPolicy, role: str) -> bool:
    """Whether the policy redacts a row of this role."""

    if role == "user":
        return policy.user_messages_enabled
    if role == "assistant":
        return policy.assistant_messages_enabled
    if role == "tool":
        return policy.transcript_enabled
    return False


def pending_redaction(
    settings: Mapping[str, Any] | None,
    *,
    role: str,
    env_type: str | None,
) -> dict[str, Any] | None:
    """Return the pending marker a saved row needs, or None when no pass will run."""

    policy = RedactionPolicy.from_settings(settings)
    if not policy.ai_active or not role_enabled(policy, role):
        return None
    return {
        "status": STATUS_PENDING,
        "policy": dict(settings) if isinstance(settings, Mapping) else {},
        "envType": (env_type or "dev").strip().lower() or "dev",
    }


def redaction_status(metadata: Mapping[str, Any] | None) -> str | None:
    """Return the stored redaction status, if any."""

    block = _redaction_block(metadata)
    if block is None:
        return None
    status = block.get("status")
    return status.strip().lower() if isinstance(status, str) else None


def is_hidden(metadata: Mapping[str, Any] | None) -> bool:
    """Whether a transcript row must stay out of every user-facing read."""

    block = _redaction_block(metadata)
    if block is None:
        return False
    if block.get("failed") is True and not isinstance(block.get("status"), str):
        return True
    return redaction_status(metadata) in _HIDDEN_STATUSES


def needs_redaction(
    metadata: Mapping[str, Any] | None,
    policy: RedactionPolicy,
) -> bool:
    """Whether a delivery-time reader must run the model pass on this row.

    Rows saved while redaction was off carry no marker; the current settings
    decide whether they need a pass now.
    """

    block = _redaction_block(metadata)
    if block is None:
        return policy.transcript_enabled and bool(policy.categories)
    status = redaction_status(metadata)
    if status in _HIDDEN_STATUSES:
        return True
    if status == STATUS_REDACTED:
        return False
    if block.get("failed") is True:
        return True
    # IMPORTANT NOTE: a row the old batcher processed carries counts but no
    # status; treating it as done avoids a second model call over masked text.
    return "categories" not in block and bool(policy.categories)


def snapshot_policy(metadata: Mapping[str, Any] | None) -> RedactionPolicy | None:
    """Return the policy captured when the row was written, if one was stored."""

    block = _redaction_block(metadata)
    if block is None:
        return None
    snapshot = block.get("policy")
    if not isinstance(snapshot, Mapping):
        return None
    return RedactionPolicy.from_settings(snapshot)


def snapshot_env_type(metadata: Mapping[str, Any] | None) -> str:
    """Return the deployment environment captured with the row's policy."""

    block = _redaction_block(metadata)
    if block is None:
        return "dev"
    env_type = block.get("envType")
    return env_type.strip().lower() if isinstance(env_type, str) else "dev"


def search_text(content: str, metadata: Mapping[str, Any] | None) -> str:
    """Return only the text a PII model should inspect for one row.

    Timing, redaction state, and frame copies are excluded: timing is not
    personal data, the state is internal, and frames repeat the content.
    """

    parts = [content.strip()] if content.strip() else []
    searchable = {
        key: value
        for key, value in (metadata or {}).items()
        if key not in _SEARCH_EXCLUDED_KEYS
    }
    if searchable:
        parts.append(json.dumps(searchable, ensure_ascii=False, default=str))
    text = "\n".join(parts).strip()
    # IMPORTANT NOTE: metadata can carry large tool arguments, so the model
    # input is bounded instead of growing with the stored payload.
    if len(text) > _MAX_SEARCH_TEXT_CHARS:
        return text[:_MAX_SEARCH_TEXT_CHARS]
    return text


def redacted_update(
    row_id: UUID,
    conversation_id: UUID,
    content: str,
    metadata: Mapping[str, Any] | None,
    values: Iterable[tuple[str, str]],
    policy: RedactionPolicy,
) -> RedactionUpdate:
    """Build the update that masks one row and marks it redacted."""

    pairs = tuple(values)
    metadata = metadata if isinstance(metadata, Mapping) else {}
    redacted_content, counts = redact_values(content, pairs, mode=policy.mode)

    tool_calls = copy.deepcopy(metadata.get("tool_calls"))
    metadata_counts: dict[str, int] = {}
    if isinstance(tool_calls, list):
        metadata_counts = redact_structure_with_values(
            tool_calls,
            pairs,
            policy.mode,
        )

    voice_history_counts: dict[str, int] = {}
    voice_history_patch: dict[str, Any] | None = None
    history = metadata.get("voice_history")
    # IMPORTANT NOTE: only toolArgs carries caller PII; schemaVersion, kind,
    # interrupted, and internal are structural and stay out of redaction.
    # The writer stores dict toolArgs only, but list/str shapes are masked too
    # so a future writer cannot leak them.
    tool_args = history.get("toolArgs") if isinstance(history, dict) else None
    if isinstance(tool_args, dict):
        redacted_args = copy.deepcopy(tool_args)
        voice_history_counts = redact_structure_with_values(
            redacted_args,
            pairs,
            policy.mode,
        )
        if voice_history_counts:
            voice_history_patch = {**history, "toolArgs": redacted_args}
    elif isinstance(tool_args, list):
        redacted_args = copy.deepcopy(tool_args)
        list_counts: dict[str, int] = {}
        for index, item in enumerate(redacted_args):
            if isinstance(item, str):
                masked, current = redact_values(item, pairs, mode=policy.mode)
                if current:
                    redacted_args[index] = masked
                    list_counts = add_counts(list_counts, current)
            else:
                current = redact_structure_with_values(item, pairs, policy.mode)
                if current:
                    list_counts = add_counts(list_counts, current)
        voice_history_counts = list_counts
        if voice_history_counts:
            voice_history_patch = {**history, "toolArgs": redacted_args}
    elif isinstance(tool_args, str) and tool_args:
        redacted_text, voice_history_counts = redact_values(
            tool_args, pairs, mode=policy.mode
        )
        if voice_history_counts:
            voice_history_patch = {**history, "toolArgs": redacted_text}

    frames = _redacted_frames(metadata, pairs, policy)
    combined_counts = add_counts(counts, metadata_counts)
    combined_counts = add_counts(combined_counts, voice_history_counts)
    patch = _metadata_patch(
        metadata,
        combined_counts,
        frames,
        tool_calls if metadata_counts else None,
        voice_history_patch,
    )
    return RedactionUpdate(
        id=row_id,
        conversation_id=conversation_id,
        original_content=content,
        content=redacted_content,
        patch=patch,
    )


def _redacted_frames(
    metadata: Mapping[str, Any],
    values: tuple[tuple[str, str], ...],
    policy: RedactionPolicy,
) -> list[dict[str, Any]] | None:
    if not policy.transcript_frames_enabled:
        return None
    if metadata.get("ui_transcript") is not True:
        return None
    frames = metadata.get("frames")
    if not isinstance(frames, list):
        return None
    redacted = redact_frames_with_values(frames, values, mode=policy.mode)
    return redacted if redacted != frames else None


def _metadata_patch(
    metadata: Mapping[str, Any],
    counts: Mapping[str, int],
    frames: list[dict[str, Any]] | None,
    tool_calls: list[dict[str, Any]] | None = None,
    voice_history: dict[str, Any] | None = None,
) -> dict[str, Any]:
    existing = _redaction_block(metadata) or {}
    existing_categories = existing.get("categories")
    categories = (
        dict(existing_categories) if isinstance(existing_categories, Mapping) else {}
    )
    for category, count in counts.items():
        categories[category] = categories.get(category, 0) + count

    # IMPORTANT NOTE: the patch replaces voice_history wholesale
    # (last-writer-wins); the pass is single-writer and the patch carries the
    # full redacted toolArgs derived from the stored row, so no merge is needed.
    patch: dict[str, Any] = {
        "redaction": {
            "status": STATUS_REDACTED,
            "categories": categories,
            "total": sum(categories.values()),
        }
    }
    if frames is not None:
        patch["frames"] = frames
    if tool_calls is not None:
        patch["tool_calls"] = tool_calls
    if voice_history is not None:
        patch["voice_history"] = voice_history
    return patch


async def apply_updates(
    session: AsyncSession,
    updates: Iterable[RedactionUpdate],
) -> set[UUID]:
    """Apply updates, returning ids whose content changed since it was read."""

    stale: set[UUID] = set()
    for update in updates:
        result = await session.execute(
            _APPLY_UPDATE,
            {
                "content": update.content,
                "patch": json.dumps(update.patch, ensure_ascii=False),
                "id": update.id,
                "conversation_id": update.conversation_id,
                "original": update.original_content,
            },
        )
        if result.rowcount == 0:
            stale.add(update.id)
    return stale


async def mark_rows_failed(
    session: AsyncSession,
    row_ids: Iterable[UUID],
) -> None:
    """Mark raw rows failed so every reader keeps hiding them."""

    patch = json.dumps({"status": STATUS_FAILED, "failed": True})
    for row_id in row_ids:
        await session.execute(_MARK_FAILED, {"id": row_id, "patch": patch})
