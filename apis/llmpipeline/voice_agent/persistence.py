"""Persistence for one voice call's messages, turn timing, and terminal status."""

from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.features.langgraph.services.conversation_service import conversation_service
from app.features.llm_providers.llm_providers_schemas import LLMRequest

from .chat_bridge import build_voice_llm_request
from .handover import agent_identity
from .metadata import VoiceJobClaims
from .realtime_adapters import normalize_realtime_provider
from .stt_adapter import build_user

RECORD_END_TIMEOUT_SECONDS = 5.0


def _voice_message_request(
    claims: VoiceJobClaims,
    agent_settings: dict,
    *,
    voice_turn_id: int | None = None,
) -> LLMRequest:
    """Build the reference-only request that ``save_message`` reads.

    IMPORTANT NOTE: message persistence reads only the channel, flow version, and
    Agent reference fields, so the provider keeps the schema valid without
    describing a chat provider for this realtime call.
    """

    realtime = agent_settings.get("realtime") or {}
    provider = (
        "googlegemini"
        if normalize_realtime_provider(realtime.get("provider")) == "gemini"
        else "openai"
    )
    return build_voice_llm_request(
        claims,
        {
            **agent_settings,
            "llm": {
                "provider": provider,
                "model": str(realtime.get("model") or ""),
            },
        },
        "",
        voice_turn_id=voice_turn_id,
    )


async def persist_voice_introduction(
    claims: VoiceJobClaims,
    agent_settings: dict,
    text: str,
) -> None:
    """Persist the spoken introduction as the conversation's opening assistant turn."""

    text = text.strip()
    if not text:
        return

    try:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            await conversation_service.save_message(
                db_session=session,
                request=_voice_message_request(
                    claims,
                    agent_settings,
                    voice_turn_id=0,
                ),
                user=build_user(claims),
                conversation_id=claims.conversation_id,
                message=AIMessage(content=text),
            )
            await session.commit()
    except Exception:
        logger.exception(
            "[voice-agent] introduction persistence failed conversation=%s",
            claims.conversation_id,
        )


async def persist_human_handoff_marker(
    claims: VoiceJobClaims,
    agent_settings: dict,
    *,
    text: str = "A person handled this call.",
    transfer_id: str | None = None,
) -> None:
    """Persist a marker that the human leg owned the call for a stretch."""

    metadata: dict[str, Any] = {"human_handoff": True}
    if transfer_id:
        metadata["voice_handoff_transfer_id"] = transfer_id
    try:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            await conversation_service.save_message(
                db_session=session,
                request=_voice_message_request(claims, agent_settings),
                user=build_user(claims),
                conversation_id=claims.conversation_id,
                message=AIMessage(content=text),
                metadata=metadata,
            )
            await session.commit()
    except Exception:
        logger.exception(
            "[voice-agent] human handoff marker persistence failed conversation=%s",
            claims.conversation_id,
        )


class VoiceTurnTimingRecorder:
    """Persist each finalized turn's timing into its conversation transcript."""

    def __init__(self, claims: VoiceJobClaims) -> None:
        self._claims = claims

    async def __call__(self, turn_id: int, timing: dict[str, Any]) -> None:
        try:
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME
            ) as session:
                await conversation_service.save_voice_turn_timing(
                    db_session=session,
                    conversation_id=self._claims.conversation_id,
                    timing=timing,
                )
                await session.commit()
        except Exception:
            logger.exception(
                "[voice-agent] turn timing persistence failed conversation=%s turn=%s",
                self._claims.conversation_id,
                turn_id,
            )


class VoiceConversationLifecycle:
    """Write the conversation's terminal status once, after the call ends."""

    def __init__(self, claims: VoiceJobClaims) -> None:
        self._claims = claims
        self._finished = False

    async def touch(self) -> None:
        """Refresh the conversation heartbeat so a live call is not reconciled away."""

        if self._finished:
            return

        try:
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME
            ) as session:
                await conversation_service.touch_voice_conversation(
                    db_session=session,
                    conversation_id=self._claims.conversation_id,
                    user_id=self._claims.user_id,
                )
                await session.commit()
        except Exception:
            logger.exception(
                "[voice-agent] conversation heartbeat failed conversation=%s",
                self._claims.conversation_id,
            )

    async def finish(self, *, failed: bool) -> None:
        if self._finished:
            return
        self._finished = True

        try:
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME
            ) as session:
                await conversation_service.finish_voice_conversation(
                    db_session=session,
                    conversation_id=self._claims.conversation_id,
                    failed=failed,
                    user_id=self._claims.user_id,
                )
                await session.commit()
        except Exception:
            logger.exception(
                "[voice-agent] conversation status persistence failed conversation=%s",
                self._claims.conversation_id,
            )

    async def record_end(
        self,
        *,
        reason: str | None = None,
        usage: dict[str, Any] | None = None,
    ) -> None:
        """Save why and when the call ended, or its token totals; never raise."""

        end: dict[str, Any] = {}
        if reason:
            end["reason"] = reason
            end["endedAt"] = datetime.now(timezone.utc).isoformat()
        if usage:
            end["usage"] = usage
        if not end:
            return

        try:
            await asyncio.wait_for(
                self._save_end(end), timeout=RECORD_END_TIMEOUT_SECONDS
            )
        except Exception:
            logger.exception(
                "[voice-agent] call end persistence failed conversation=%s",
                self._claims.conversation_id,
            )

    async def _save_end(self, end: dict[str, Any]) -> None:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            await conversation_service.save_voice_call_end(
                db_session=session,
                conversation_id=self._claims.conversation_id,
                end=end,
            )
            await session.commit()


class VoiceRealtimeTranscriptWriter:
    """Persist one live realtime call's finalized items in arrival order.

    LiveKit emits ``conversation_item_added`` synchronously, so items are queued
    and written by one worker: the transcript keeps the spoken order and no
    message is inserted twice.
    """

    def __init__(self, claims: VoiceJobClaims, agent_settings: dict) -> None:
        self._claims = claims
        self._agent_settings = agent_settings
        self._user = build_user(claims)
        self._queue: asyncio.Queue[
            tuple[BaseMessage, dict | None, dict] | None
        ] = asyncio.Queue()
        self._persisted_ids: set[str] = set()
        self._task: asyncio.Task[None] | None = None
        self._pending_handover: dict | None = None

    def set_agent_settings(self, agent_settings: dict) -> None:
        """Attribute items added from now on to the agent that produced them."""

        self._agent_settings = agent_settings

    def set_pending_handover(self, handover: dict | None) -> None:
        """Record the handover the manager's first assistant row belongs to."""

        self._pending_handover = handover

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    def add(
        self,
        role: str,
        text: str,
        message_id: str | None = None,
        timing: dict | None = None,
        turn_id: int | None = None,
        interrupted: bool | None = None,
        metadata: dict | None = None,
    ) -> None:
        text = text.strip()
        if self._task is None or not text or role not in ("user", "assistant"):
            return
        if message_id:
            if message_id in self._persisted_ids:
                return
            self._persisted_ids.add(message_id)

        message: BaseMessage = (
            HumanMessage(content=text) if role == "user" else AIMessage(content=text)
        )
        if message_id:
            message.id = message_id
        row_metadata = self._row_metadata(
            role, timing, turn_id, interrupted=interrupted
        )
        if metadata:
            row_metadata = {**(row_metadata or {}), **metadata}
        self._queue.put_nowait((message, row_metadata or None, self._agent_settings))

    def add_tool_call(self, tool_call: dict) -> None:
        if self._task is None:
            return
        tool_call_id = str(tool_call.get("tool_call_id") or "")
        if not tool_call_id or tool_call_id in self._persisted_ids:
            return
        self._persisted_ids.add(tool_call_id)

        message = ToolMessage(
            content=str(tool_call.get("content") or ""),
            tool_call_id=tool_call_id,
            name=str(tool_call.get("name") or ""),
        )
        voice_history: dict | None = None
        args = tool_call.get("args")
        if isinstance(args, dict) and args:
            voice_history = {
                "schemaVersion": 1,
                "kind": "annotations",
                "toolArgs": copy.deepcopy(args),
            }
        metadata = {
            **(self._row_metadata("tool", None, tool_call.get("turnId")) or {}),
            "status": tool_call.get("status"),
            "duration_ms": tool_call.get("duration_ms"),
        }
        if voice_history is not None:
            metadata["voice_history"] = voice_history
        self._queue.put_nowait((message, metadata, self._agent_settings))

    def _row_metadata(
        self,
        role: str,
        timing: dict | None,
        turn_id: int | None = None,
        interrupted: bool | None = None,
    ) -> dict | None:
        metadata: dict = {}
        if role in ("assistant", "tool"):
            metadata["agent"] = agent_identity(self._agent_settings)
        if role == "assistant":
            metadata["voice_engine"] = "realtime"
        if turn_id is not None:
            metadata["voice_turn_id"] = turn_id
        if timing:
            metadata["voice_turn_timing"] = timing
        if role == "assistant" and self._pending_handover is not None:
            metadata["voice_handover"] = self._pending_handover
            self._pending_handover = None
        if role == "assistant" and interrupted:
            metadata["voice_history"] = {
                "schemaVersion": 1,
                "kind": "annotations",
                "interrupted": True,
            }
        return metadata or None

    async def flush(self) -> None:
        """Wait until every queued row is persisted, without closing the writer."""

        if self._task is None:
            return
        await self._queue.join()

    async def aclose(self) -> None:
        if self._task is None:
            return
        self._queue.put_nowait(None)
        await self._task
        self._task = None

    async def _run(self) -> None:
        while True:
            item = await self._queue.get()
            try:
                if item is None:
                    return
                await self._save(*item)
            except Exception:
                logger.exception(
                    "[voice-agent] realtime message persistence failed conversation=%s",
                    self._claims.conversation_id,
                )
            finally:
                self._queue.task_done()

    async def _save(
        self,
        message: BaseMessage,
        metadata: dict | None,
        agent_settings: dict,
    ) -> None:
        request = _voice_message_request(self._claims, agent_settings)

        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            await conversation_service.save_message(
                db_session=session,
                request=request,
                user=self._user,
                conversation_id=self._claims.conversation_id,
                message=message,
                metadata=metadata,
            )
            await session.commit()
