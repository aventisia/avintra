"""Closes voice conversations whose worker stopped sending heartbeats.

A worker refreshes its conversation's ``LastModifiedOn`` every minute while the
call is live. When the process dies without running its teardown, that stamp
stops moving and this sweep marks the row failed, so the UI does not show a
call as active forever.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.features.langgraph.checkpoint.models import Conversation
from app.features.langgraph.checkpoint.persistence import attach_voice_call_end

from .transcript_recovery import redact_pending_transcript_rows

VOICE_HEARTBEAT_STALE_SECONDS = 600
VOICE_RECONCILE_INTERVAL_SECONDS = 300
PROCESS_STARTED_AT = datetime.now(timezone.utc)


async def close_stale_voice_conversations() -> int:
    """Redact a stale call's pending rows, then mark its conversation failed."""

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=VOICE_HEARTBEAT_STALE_SECONDS)
    stale_conditions = (
        func.lower(Conversation.channel) == "voice",
        func.lower(Conversation.status) == "active",
        Conversation.last_modified_on < cutoff,
    )

    try:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            result = await session.execute(
                select(Conversation.id, Conversation.last_modified_on).where(
                    *stale_conditions
                )
            )
            last_seen = {row.id: row.last_modified_on for row in result.all()}
            stale_ids = list(last_seen)
    except Exception:
        logger.exception("[voice-reconciler] stale conversation sweep failed")
        return 0

    if not stale_ids:
        return 0

    # IMPORTANT NOTE: a recovery credential only works while the call is active,
    # so the rows are finished before the status change closes that window.
    try:
        await redact_pending_transcript_rows(conversation_ids=stale_ids)
    except Exception:
        logger.exception("[voice-reconciler] stale transcript recovery failed")

    try:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            result = await session.execute(
                update(Conversation)
                .where(*stale_conditions, Conversation.id.in_(stale_ids))
                .values(status="Failed", last_modified_on=now)
                .returning(Conversation.id)
            )
            closed_ids = list(result.scalars().all())
            await session.commit()
    except Exception:
        logger.exception("[voice-reconciler] stale conversation sweep failed")
        return 0

    try:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            for conversation_id in closed_ids:
                await attach_voice_call_end(
                    session,
                    str(conversation_id),
                    {
                        "reason": "connection_lost",
                        "endedAt": last_seen[conversation_id].isoformat(),
                    },
                )
            await session.commit()
    except Exception:
        logger.exception("[voice-reconciler] call end persistence failed")

    if closed_ids:
        logger.warning(
            "[voice-reconciler] closed %d stale voice conversation(s)",
            len(closed_ids),
        )
    return len(closed_ids)


async def redact_leftover_voice_transcripts() -> int:
    """Finish pending rows the previous process left in a finished or stale call.

    Any call still active at process start belongs to a worker that is gone, so
    its rows are redacted now instead of waiting for the heartbeat timeout.
    """

    return await redact_pending_transcript_rows(stale_before=PROCESS_STARTED_AT)


@dataclass
class VoiceReconciler:
    """A reconciler loop running in the API event loop."""

    stop: asyncio.Event
    task: asyncio.Task[None] | None = None


async def _reconcile(reconciler: VoiceReconciler) -> None:
    try:
        await redact_leftover_voice_transcripts()
    except Exception:
        logger.exception("[voice-reconciler] startup transcript recovery failed")

    while not reconciler.stop.is_set():
        try:
            await asyncio.wait_for(
                reconciler.stop.wait(),
                timeout=VOICE_RECONCILE_INTERVAL_SECONDS,
            )
            return
        except TimeoutError:
            pass
        await close_stale_voice_conversations()


def start_reconciler() -> VoiceReconciler:
    """Start the stale-session sweep in the API event loop."""

    reconciler = VoiceReconciler(stop=asyncio.Event())
    reconciler.task = asyncio.create_task(
        _reconcile(reconciler),
        name="voice-session-reconciler",
    )
    return reconciler


async def stop_reconciler(reconciler: VoiceReconciler, timeout: float = 5) -> None:
    """Stop the sweep and wait briefly for an in-flight database call."""

    reconciler.stop.set()
    if reconciler.task is None:
        return
    try:
        await asyncio.wait_for(reconciler.task, timeout=timeout)
    except asyncio.TimeoutError:
        reconciler.task.cancel()
        await asyncio.gather(reconciler.task, return_exceptions=True)
