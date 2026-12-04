"""Background AI redaction for one voice call's saved transcript rows.

Rows are written immediately. This batcher polls the same conversation, sends
batches to the configured model, and updates rows in place only after a
successful call. It never sits on the conversation path.
"""

from __future__ import annotations

import asyncio
import copy
import json
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select, text

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.checkpoint.models import ConversationMessage
from app.features.redaction import (
    RedactionPolicy,
    add_counts,
    redact_frames_with_values,
    redact_structure_with_values,
    redact_values,
)
from app.features.redaction.ai_detector import (
    AiPiiDetector,
    call_detector_with_retries,
)

from .metadata import VoiceJobClaims

_UPDATE_MESSAGE = text(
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
    SET "Metadata" = COALESCE("Metadata", '{}'::jsonb) || CAST(:patch AS jsonb)
    WHERE "Id" = :id
      AND ("Metadata" IS NULL OR "Metadata"->'redaction' IS NULL)
    """
)

_MAX_FLUSH_PASSES = 5


@dataclass(frozen=True)
class _PendingMessage:
    id: UUID
    content: str
    metadata: dict[str, Any]
    search_text: str


@dataclass(frozen=True)
class _RedactedMessage:
    row: _PendingMessage
    content: str
    metadata_patch: dict[str, Any]


class VoiceRedactionBatcher:
    """Poll one conversation and apply AI redaction in bounded background batches."""

    def __init__(
        self,
        claims: VoiceJobClaims,
        agent_settings: dict,
        policy: RedactionPolicy,
        user: User,
    ) -> None:
        if policy.ai is None:
            raise ValueError("AI redaction requires a configured model")

        self._claims = claims
        self._conversation_id = UUID(claims.conversation_id)
        self._policy = policy
        self._detector = AiPiiDetector(
            policy.ai,
            user,
            categories=policy.ai_categories,
            mode=policy.mode,
            ref_id=str(claims.flow_id),
            ref_name=str(agent_settings.get("agentName") or ""),
        )
        self._seen_ids: set[UUID] = set()
        self._pending_since: dict[UUID, float] = {}
        self._task: asyncio.Task[None] | None = None
        self._closing = False
        self._flush_failed = False
        self._wake = asyncio.Event()

    def start(self) -> None:
        """Start polling without blocking the caller."""

        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def aclose(self, *, flush: bool = True) -> None:
        """Stop polling; with ``flush`` process every remaining pending row first."""

        self._closing = True
        self._wake.set()
        task = self._task
        if task is None:
            return
        if flush:
            await task
        else:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._task = None

    # IMPORTANT NOTE: a DB or detector failure must not end the call or the
    # background task; terminal per-row failures are handled inside the batch.
    async def _run(self) -> None:
        while not self._closing:
            try:
                await self._poll_once()
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning(
                    "[voice-agent] transcript AI redaction poll failed conversation=%s error=%s",
                    self._claims.conversation_id,
                    type(error).__name__,
                )
            if self._closing:
                break
            await self._sleep_poll()

        for _ in range(_MAX_FLUSH_PASSES):
            try:
                processed = await self._poll_once(force=True)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning(
                    "[voice-agent] transcript AI redaction flush failed conversation=%s error=%s",
                    self._claims.conversation_id,
                    type(error).__name__,
                )
                await self.mark_failed()
                return
            if not processed:
                if self._flush_failed:
                    await self.mark_failed()
                return
        await self.mark_failed()

    async def _sleep_poll(self) -> None:
        try:
            await asyncio.wait_for(
                self._wake.wait(),
                timeout=settings.VOICE_PII_BATCH_POLL_SECONDS,
            )
        except TimeoutError:
            pass
        finally:
            self._wake.clear()

    async def _poll_once(self, *, force: bool = False) -> int:
        rows = await self._fetch_pending()
        if not rows:
            return 0
        if not force and not self._batch_ready(rows, time.monotonic()):
            return 0
        batch = self._select_batch(rows)
        processed = await self._process_batch(batch, flush=force)
        if force and processed == 0:
            self._flush_failed = True
        return processed

    async def _fetch_pending(self) -> list[_PendingMessage]:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            query = select(ConversationMessage).where(
                ConversationMessage.conversation_id == self._conversation_id,
                ConversationMessage.role.in_(("user", "assistant", "tool")),
            )
            if self._seen_ids:
                query = query.where(ConversationMessage.id.notin_(self._seen_ids))
            result = await session.execute(
                query.order_by(ConversationMessage.created_on)
            )
            records = result.scalars().all()

        rows: list[_PendingMessage] = []
        for record in records:
            if record.id in self._seen_ids:
                continue
            if not self._role_enabled(record.role):
                self._seen_ids.add(record.id)
                continue
            content = record.content or ""
            metadata = (
                record.message_metadata
                if isinstance(record.message_metadata, dict)
                else {}
            )
            search_text = _search_text(content, metadata)
            if not search_text:
                self._seen_ids.add(record.id)
                continue
            rows.append(_PendingMessage(record.id, content, metadata, search_text))
            self._pending_since.setdefault(record.id, time.monotonic())

        pending_ids = {row.id for row in rows}
        self._pending_since = {
            message_id: since
            for message_id, since in self._pending_since.items()
            if message_id in pending_ids
        }
        return rows

    def _role_enabled(self, role: str) -> bool:
        if role == "user":
            return self._policy.user_messages_enabled
        if role == "assistant":
            return self._policy.assistant_messages_enabled
        return self._policy.transcript_enabled

    def _batch_ready(self, rows: list[_PendingMessage], now: float) -> bool:
        if len(rows) >= self._max_messages():
            return True
        if sum(len(row.search_text) for row in rows) >= self._max_chars():
            return True
        oldest = self._pending_since.get(rows[0].id)
        return (
            oldest is not None
            and now - oldest >= settings.VOICE_PII_BATCH_MAX_AGE_SECONDS
        )

    def _select_batch(self, rows: list[_PendingMessage]) -> list[_PendingMessage]:
        max_messages = self._max_messages()
        max_chars = self._max_chars()
        batch: list[_PendingMessage] = []
        characters = 0

        for row in rows:
            if batch and (
                len(batch) >= max_messages
                or characters + len(row.search_text) > max_chars
            ):
                break
            batch.append(row)
            characters += len(row.search_text)
            if len(batch) >= max_messages or characters >= max_chars:
                break

        return batch

    def _max_messages(self) -> int:
        return max(1, settings.VOICE_PII_BATCH_MAX_MESSAGES)

    def _max_chars(self) -> int:
        return max(1, settings.VOICE_PII_BATCH_MAX_CHARS)

    async def _process_batch(
        self, batch: list[_PendingMessage], *, flush: bool = False
    ) -> int:
        outcomes = await self._redact_with_retries(batch, flush=flush)
        if outcomes is None:
            # IMPORTANT NOTE: a failed batch stays pending so a later poll or the
            # session-end flush can retry it; marking it seen would leave raw rows.
            return 0

        updates: list[_RedactedMessage] = []
        for row, outcome in zip(batch, outcomes):
            if not outcome.values:
                continue
            content, counts = redact_values(
                row.content,
                outcome.values,
                mode=self._policy.mode,
            )
            metadata = copy.deepcopy(row.metadata)
            tool_calls = metadata.get("tool_calls")
            metadata_counts: dict[str, int] = {}
            if isinstance(tool_calls, list):
                metadata_counts = redact_structure_with_values(
                    tool_calls,
                    outcome.values,
                    self._policy.mode,
                )
            frames = self._redacted_frames(row, outcome.values)
            patch = _metadata_patch(
                row,
                add_counts(counts, metadata_counts),
                frames,
                tool_calls if metadata_counts else None,
            )
            updates.append(_RedactedMessage(row, content, patch))

        stale = await self._apply_updates(updates)
        for row in batch:
            if row.id in stale:
                continue
            self._seen_ids.add(row.id)
            self._pending_since.pop(row.id, None)
        return len(batch) - len(stale)

    async def mark_failed(self) -> None:
        """Mark every still-pending row so raw rows are never silent."""

        pending = list(self._pending_since)
        if not pending:
            return

        try:
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME
            ) as session:
                for message_id in pending:
                    await session.execute(
                        _MARK_FAILED,
                        {
                            "id": message_id,
                            "patch": json.dumps({"redaction": {"failed": True}}),
                        },
                    )
                await session.commit()
        except Exception as error:
            logger.warning(
                "[voice-agent] transcript redaction failure marker failed conversation=%s error=%s",
                self._claims.conversation_id,
                type(error).__name__,
            )

    async def _redact_with_retries(
        self, batch: list[_PendingMessage], *, flush: bool = False
    ):
        return await call_detector_with_retries(
            lambda: self._detector.redact([row.search_text for row in batch]),
            flush=flush,
            conversation_id=self._claims.conversation_id,
            label="transcript AI redaction failed",
            rows=len(batch),
        )

    def _redacted_frames(
        self,
        row: _PendingMessage,
        values: tuple[tuple[str, str], ...],
    ) -> list[dict[str, Any]] | None:
        if not self._policy.transcript_frames_enabled:
            return None
        if row.metadata.get("ui_transcript") is not True:
            return None
        frames = row.metadata.get("frames")
        if not isinstance(frames, list):
            return None
        redacted = redact_frames_with_values(frames, values, mode=self._policy.mode)
        return redacted if redacted != frames else None

    async def _apply_updates(self, updates: list[_RedactedMessage]) -> set[UUID]:
        """Apply updates and return ids whose text changed since it was read."""

        if not updates:
            return set()

        stale: set[UUID] = set()
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            for update in updates:
                result = await session.execute(
                    _UPDATE_MESSAGE,
                    {
                        "content": update.content,
                        "patch": json.dumps(update.metadata_patch, ensure_ascii=False),
                        "id": update.row.id,
                        "conversation_id": self._conversation_id,
                        "original": update.row.content,
                    },
                )
                if result.rowcount == 0:
                    stale.add(update.row.id)
            await session.commit()
        return stale


def _search_text(content: str, metadata: dict[str, Any]) -> str:
    parts = [content.strip()] if content.strip() else []
    # shortcut: frames echo the message content, so they are skipped here; revisit
    # if frames start carrying text that never appears in content or tool calls.
    searchable = {
        key: value
        for key, value in metadata.items()
        if key not in ("redaction", "frames")
    }
    if searchable:
        parts.append(json.dumps(searchable, ensure_ascii=False, default=str))
    return "\n".join(parts).strip()


def _metadata_patch(
    row: _PendingMessage,
    counts: dict[str, int],
    frames: list[dict[str, Any]] | None,
    tool_calls: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    existing = row.metadata.get("redaction")
    existing = existing if isinstance(existing, dict) else {}
    existing_categories = existing.get("categories")
    categories = (
        dict(existing_categories) if isinstance(existing_categories, dict) else {}
    )
    for category, count in counts.items():
        categories[category] = categories.get(category, 0) + count

    patch: dict[str, Any] = {
        "redaction": {
            "categories": categories,
            "total": sum(categories.values()),
        }
    }
    if frames is not None:
        patch["frames"] = frames
    if tool_calls is not None:
        patch["tool_calls"] = tool_calls
    return patch
