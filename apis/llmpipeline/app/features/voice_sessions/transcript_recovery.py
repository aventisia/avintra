"""Redact transcript rows a stopped voice worker left pending.

A live call's batcher is the only writer while the worker is healthy. When the
worker dies, this sweep finishes its pending rows from the policy snapshot each
row carries, so raw text never becomes visible and the work is not lost.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Sequence
from uuid import UUID

from sqlalchemy import and_, func, or_, select

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.checkpoint.models import (
    Conversation,
    ConversationMessage,
)
from app.features.redaction import (
    STATUS_FAILED,
    STATUS_PENDING,
    apply_updates,
    mark_rows_failed,
    redacted_update,
    search_text,
    snapshot_env_type,
    snapshot_policy,
)
from app.features.redaction.ai_detector import (
    AiPiiDetector,
    call_detector_with_retries,
)

from .worker_token import issue_recovery_token


@dataclass(frozen=True)
class _PendingRow:
    message: ConversationMessage
    conversation: Conversation


async def redact_pending_transcript_rows(
    *,
    conversation_ids: Sequence[UUID] | None = None,
    stale_before: datetime | None = None,
) -> int:
    """Redact every pending row this sweep owns and return how many finished.

    ``conversation_ids`` scopes the sweep to calls the reconciler found stale.
    ``stale_before`` scopes it to terminal calls and calls with an expired
    heartbeat, which is the startup case.
    """

    if conversation_ids is None and stale_before is None:
        raise ValueError("A recovery sweep needs conversation ids or a stale cutoff")

    rows = await _load_pending(
        conversation_ids=conversation_ids,
        stale_before=stale_before,
    )
    if not rows:
        return 0

    total = 0
    for group in _policy_groups(rows):
        total += await _redact_group(group)
    if total:
        logger.info("[voice-recovery] redacted %d pending transcript row(s)", total)
    return total


async def _load_pending(
    *,
    conversation_ids: Sequence[UUID] | None,
    stale_before: datetime | None,
) -> list[_PendingRow]:
    status = ConversationMessage.message_metadata["redaction"]["status"].astext
    legacy_failed = (
        ConversationMessage.message_metadata["redaction"]["failed"].astext == "true"
    )
    statement = (
        select(ConversationMessage, Conversation)
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(
            ConversationMessage.role.in_(("user", "assistant", "tool")),
            or_(
                status.in_((STATUS_PENDING, STATUS_FAILED)),
                and_(status.is_(None), legacy_failed),
            ),
        )
        .order_by(ConversationMessage.created_on)
    )
    if conversation_ids is not None:
        statement = statement.where(
            ConversationMessage.conversation_id.in_(conversation_ids)
        )
    if stale_before is not None:
        statement = statement.where(
            or_(
                func.lower(Conversation.status) != "active",
                Conversation.last_modified_on < stale_before,
            )
        )

    async with get_db_session_context(settings.POSTGRESQL_WORKSPACE_DB_NAME) as session:
        result = await session.execute(statement)
        return [_PendingRow(message, conversation) for message, conversation in result.all()]


def _policy_groups(rows: Sequence[_PendingRow]) -> list[list[_PendingRow]]:
    groups: dict[tuple[UUID, str], list[_PendingRow]] = {}
    for row in rows:
        key = (
            row.conversation.id,
            repr(snapshot_policy(row.message.message_metadata)),
        )
        groups.setdefault(key, []).append(row)
    return list(groups.values())


async def _redact_group(rows: Sequence[_PendingRow]) -> int:
    conversation = rows[0].conversation
    policy = snapshot_policy(rows[0].message.message_metadata)
    if policy is None or not policy.ai_active:
        await _fail(rows, conversation)
        return 0

    user = _recovery_user(conversation, snapshot_env_type(rows[0].message.message_metadata))
    detector = AiPiiDetector(
        policy.ai,
        user,
        categories=policy.ai_categories,
        mode=policy.mode,
        ref_id=str(conversation.flow_version_id),
    )

    total = 0
    for batch in _batches(rows):
        outcomes = await call_detector_with_retries(
            lambda: detector.redact(
                [
                    search_text(row.message.content or "", row.message.message_metadata)
                    for row in batch
                ]
            ),
            # IMPORTANT NOTE: one failed attempt marks the batch failed and a later
            # sweep retries it; retrying here would stall the stale-call cleanup.
            flush=True,
            conversation_id=str(conversation.id),
            label="transcript recovery AI redaction failed",
            rows=len(batch),
        )
        if outcomes is None:
            await _fail(batch, conversation)
            continue

        updates = [
            redacted_update(
                row.message.id,
                row.message.conversation_id,
                row.message.content or "",
                row.message.message_metadata,
                result.values,
                policy,
            )
            for row, result in zip(batch, outcomes)
        ]
        try:
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME
            ) as session:
                stale = await apply_updates(session, updates)
                await session.commit()
        except Exception:
            logger.exception(
                "[voice-recovery] transcript update failed conversation=%s",
                conversation.id,
            )
            await _fail(batch, conversation)
            continue

        # IMPORTANT NOTE: a row whose text changed during the model call keeps its
        # pending marker and a later sweep retries it instead of showing it raw.
        total += len(batch) - len(stale)
    return total


def _batches(rows: Sequence[_PendingRow]) -> list[list[_PendingRow]]:
    max_messages = max(1, settings.VOICE_PII_BATCH_MAX_MESSAGES)
    max_chars = max(1, settings.VOICE_PII_BATCH_MAX_CHARS)
    batches: list[list[_PendingRow]] = []
    batch: list[_PendingRow] = []
    characters = 0

    for row in rows:
        size = len(
            search_text(row.message.content or "", row.message.message_metadata)
        )
        if batch and (
            len(batch) >= max_messages or characters + size > max_chars
        ):
            batches.append(batch)
            batch = []
            characters = 0
        batch.append(row)
        characters += size
        if len(batch) >= max_messages or characters >= max_chars:
            batches.append(batch)
            batch = []
            characters = 0

    if batch:
        batches.append(batch)
    return batches


async def _fail(rows: Iterable[_PendingRow], conversation: Conversation) -> None:
    ids = [row.message.id for row in rows]
    try:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            await mark_rows_failed(session, ids)
            await session.commit()
    except Exception:
        logger.exception(
            "[voice-recovery] transcript failure marker failed conversation=%s",
            conversation.id,
        )


def _recovery_user(conversation: Conversation, env_type: str) -> User:
    user = User(
        user_id=conversation.user_id,
        username=str(conversation.user_id),
        roles=[],
        tenant_id=conversation.tenant_id,
        space_id=str(conversation.space_id) if conversation.space_id else None,
        env_type=env_type,
    )
    if str(conversation.status).lower() != "active":
        return user

    try:
        user.access_token = issue_recovery_token(
            user,
            conversation_id=conversation.id,
        )
    except Exception:
        # IMPORTANT NOTE: without a token only a platform model can run; a BYOK
        # model fails closed and the rows stay hidden instead of shipping raw.
        logger.warning(
            "[voice-recovery] recovery credential unavailable conversation=%s",
            conversation.id,
        )
    return user
