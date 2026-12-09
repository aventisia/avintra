"""Background AI redaction for one voice call's saved transcript rows.

Rows are written immediately. This batcher polls the same conversation, sends
batches to the configured model, and updates rows in place only after a
successful call. It never sits on the conversation path.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.checkpoint.models import ConversationMessage
from app.features.redaction import (
    STATUS_REDACTED,
    RedactionPolicy,
    apply_updates,
    mark_rows_failed,
    redaction_status,
    redacted_update,
    role_enabled,
    search_text,
)
from app.features.redaction.ai_detector import (
    AiPiiDetector,
    call_detector_with_retries,
)

from .metadata import VoiceJobClaims

_MAX_FLUSH_PASSES = 5


@dataclass(frozen=True)
class _PendingMessage:
    id: UUID
    content: str
    metadata: dict[str, Any]
    search_text: str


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
            metadata = (
                record.message_metadata
                if isinstance(record.message_metadata, dict)
                else {}
            )
            if redaction_status(metadata) == STATUS_REDACTED:
                self._seen_ids.add(record.id)
                continue
            content = record.content or ""
            rows.append(
                _PendingMessage(
                    record.id,
                    content,
                    metadata,
                    search_text(content, metadata),
                )
            )
            self._pending_since.setdefault(record.id, time.monotonic())

        pending_ids = {row.id for row in rows}
        self._pending_since = {
            message_id: since
            for message_id, since in self._pending_since.items()
            if message_id in pending_ids
        }
        return rows

    def _role_enabled(self, role: str) -> bool:
        return role_enabled(self._policy, role)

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
        detectable = [row for row in batch if row.search_text]
        undetectable = [row for row in batch if not row.search_text]

        outcomes = (
            await self._redact_with_retries(detectable, flush=flush)
            if detectable
            else []
        )
        if outcomes is None:
            # IMPORTANT NOTE: a failed batch stays pending so a later poll or the
            # session-end flush can retry it; marking it seen would leave raw rows.
            return 0

        updates = [
            redacted_update(
                row.id,
                self._conversation_id,
                row.content,
                row.metadata,
                (),
                self._policy,
            )
            for row in undetectable
        ]
        for row, outcome in zip(detectable, outcomes):
            updates.append(
                redacted_update(
                    row.id,
                    self._conversation_id,
                    row.content,
                    row.metadata,
                    outcome.values,
                    self._policy,
                )
            )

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
                await mark_rows_failed(session, pending)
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

    async def _apply_updates(self, updates) -> set[UUID]:
        """Apply updates and return ids whose text changed since it was read."""

        if not updates:
            return set()

        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            stale = await apply_updates(session, updates)
            await session.commit()
        return stale
