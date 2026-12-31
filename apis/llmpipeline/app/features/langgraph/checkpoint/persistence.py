"""Persistence helpers for LangGraph chat threads and messages.

- Temporary chats use the in-memory ``graph_memory`` saver only.
- Non-temporary chats are persisted to the Workspace DB using the
  ``run_Conversations`` / ``run_ConversationMessages`` tables.
"""

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import logger
from app.features.langgraph.checkpoint.models import (
    Conversation,
    ConversationMessage,
)
from app.features.llm_providers.kb_context_markers import (
    KB_CONTEXT_CLOSE,
    KB_CONTEXT_OPEN,
)
from app.features.redaction import pending_redaction

TERMINAL_CONVERSATION_STATUSES = {"Completed", "Failed", "AccessRevoked", "Archived"}

# shortcut: a caller who literally utters both markers loses that text; only
# matters if real transcripts ever show it.
_KB_CONTEXT_BLOCK = re.compile(
    re.escape(KB_CONTEXT_OPEN) + r".*?" + re.escape(KB_CONTEXT_CLOSE) + r"\s*",
    re.DOTALL,
)


def _message_role(message: BaseMessage) -> str:
    """Map a LangChain message to a conversation role string."""

    if isinstance(message, HumanMessage):
        return "user"
    if isinstance(message, AIMessage):
        return "assistant"
    if isinstance(message, SystemMessage):
        return "system"
    if isinstance(message, ToolMessage):
        return "tool"

    return "unknown"


def _message_content(message: BaseMessage) -> str:
    """Extract the plain-text user-visible content of a message.

    Only the actual text content is stored in the ``Content`` column.
    Provider metadata, tool calls, and message repr details are kept in the
    separate ``Metadata`` JSONB column.
    """

    content = getattr(message, "content", "")

    if isinstance(content, list):
        content = "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict)
        )
    elif not isinstance(content, str):
        content = str(content)

    # IMPORTANT NOTE: KB retrieval is model-only context. Persisting it as the
    # caller's message leaks the whole context block into the conversation
    # transcript, so only the original input is stored.
    if isinstance(message, HumanMessage) and KB_CONTEXT_OPEN in content:
        return _KB_CONTEXT_BLOCK.sub("", content).strip()

    return content


def _message_metadata(
    message: BaseMessage,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Capture provider-specific metadata for storage."""

    metadata: dict[str, Any] = {
        "tool_calls": getattr(message, "tool_calls", None),
        "tool_call_id": getattr(message, "tool_call_id", None),
        "name": getattr(message, "name", None),
        "message_id": getattr(message, "id", None),
    }

    if isinstance(message, AIMessage):
        metadata["response_metadata"] = message.response_metadata or {}
        if message.usage_metadata:
            metadata["usage_metadata"] = message.usage_metadata

    if isinstance(message, ToolMessage):
        metadata["status"] = getattr(message, "status", None)

    if extra_metadata:
        metadata.update(extra_metadata)

    # Filter out empty values but keep explicit False/0. Tool calls are
    # preserved as [] when present so they can be replayed to the model.
    return {
        k: v
        for k, v in metadata.items()
        if v is not None and v != []
    }


async def ensure_conversation(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    conversation_id: str,
    flow_version_id: str,
    channel: str,
    audit_user_id: uuid.UUID,
) -> Conversation:
    """Fetch an existing conversation or create it if it does not exist."""

    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except ValueError as exc:
        logger.error(
            "Invalid conversation_id UUID: %s",
            conversation_id,
        )
        raise exc

    try:
        flow_version_uuid = uuid.UUID(flow_version_id)
    except ValueError as exc:
        logger.error(
            "Invalid flow_version_id UUID: %s",
            flow_version_id,
        )
        raise exc

    result = await session.execute(
        select(Conversation).where(Conversation.id == conversation_uuid)
    )
    conversation = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)

    if conversation is not None:
        # IMPORTANT NOTE: a supplied conversation id must never let a turn
        # append to another person's thread, even if a caller skips the
        # ChatService entry check.
        if conversation.tenant_id != tenant_id or conversation.user_id != user_id:
            raise PermissionError("Conversation not found.")
        conversation.last_modified_by_user_id = audit_user_id
        conversation.last_modified_on = now
        await session.flush()
        return conversation

    conversation = Conversation(
        id=conversation_uuid,
        tenant_id=tenant_id,
        user_id=user_id,
        flow_version_id=flow_version_uuid,
        channel=channel,
        status="active",
        created_by_user_id=audit_user_id,
        last_modified_by_user_id=audit_user_id,
        created_on=now,
        last_modified_on=now,
    )
    session.add(conversation)
    await session.flush()
    await session.refresh(conversation)

    logger.debug(
        "Created conversation. conversation_id=%s tenant=%s user=%s flow_version=%s",
        conversation_id,
        tenant_id,
        user_id,
        flow_version_id,
    )

    return conversation


async def get_conversation_owner(
    session: AsyncSession,
    conversation_id: str,
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Return the stored conversation's ``(tenant_id, user_id)``, if any."""

    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except (TypeError, ValueError):
        return None

    result = await session.execute(
        select(Conversation.tenant_id, Conversation.user_id).where(
            Conversation.id == conversation_uuid
        )
    )
    return result.first()


async def save_message(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    conversation_id: str,
    message: BaseMessage,
    metadata: dict[str, Any] | None = None,
    redaction: dict[str, Any] | None = None,
    redaction_env_type: str = "dev",
) -> None:
    """Persist a single LangChain message for a conversation."""

    # IMPORTANT NOTE: only user/assistant/tool messages are conversation; a system prompt saved by an earlier build must never be replayed to the model.
    if isinstance(message, SystemMessage):
        logger.debug(
            "Skipped system message persistence. conversation_id=%s",
            conversation_id,
        )
        return

    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except ValueError:
        logger.error(
            "Cannot save message; invalid conversation_id UUID: %s",
            conversation_id,
        )
        return

    message_metadata = _message_metadata(message, metadata)
    pending = pending_redaction(
        redaction,
        role=_message_role(message),
        env_type=redaction_env_type,
    )
    if pending is not None:
        message_metadata["redaction"] = pending
    content = _message_content(message)

    session.add(
        ConversationMessage(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            conversation_id=conversation_uuid,
            role=_message_role(message),
            content=content,
            message_metadata=message_metadata if message_metadata else None,
            created_on=datetime.now(timezone.utc),
        )
    )

    logger.debug(
        "Persisted %s message for conversation %s.",
        _message_role(message),
        conversation_id,
    )


async def save_transcript(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    conversation_id: str,
    content: str,
    frames: list[dict[str, Any]],
    decisions: dict[str, str] | None = None,
    metadata: dict[str, Any] | None = None,
    redaction: dict[str, Any] | None = None,
    redaction_env_type: str = "dev",
) -> None:
    """Persist a UI-only transcript row for a streamed assistant turn.

    The row is not part of the model history: ``load_messages`` skips it. It
    carries the normalized SSE ``frames`` so the chat UI can rebuild the same
    structured content (skills, tool calls, approvals, text) after a reload.
    """

    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except ValueError:
        logger.error(
            "Cannot save transcript; invalid conversation_id UUID: %s",
            conversation_id,
        )
        return

    content = content or ""
    transcript_metadata: dict[str, Any] = {
        "ui_transcript": True,
        "frames": frames,
        **(metadata or {}),
    }
    if decisions:
        transcript_metadata["decisions"] = decisions
    pending = pending_redaction(
        redaction,
        role="assistant",
        env_type=redaction_env_type,
    )
    if pending is not None:
        transcript_metadata["redaction"] = pending

    session.add(
        ConversationMessage(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            conversation_id=conversation_uuid,
            role="assistant",
            content=content,
            message_metadata=transcript_metadata,
            created_on=datetime.now(timezone.utc),
        )
    )

    logger.debug(
        "Persisted UI transcript for conversation %s.",
        conversation_id,
    )


def rows_after_user_turns(rows: list[Any], keep_user_turns: int) -> list[Any]:
    """Return the rows from the user turn after the first ``keep_user_turns`` onward."""

    seen = 0
    for index, row in enumerate(rows):
        if row.role == "user":
            if seen == keep_user_turns:
                return rows[index:]
            seen += 1
    return []


async def truncate_messages(
    session: AsyncSession,
    conversation_id: str,
    keep_user_turns: int,
) -> int:
    """Delete every message from the user turn after the first ``keep_user_turns``.

    Regenerating or editing a message replays that turn, so the old turn and
    everything after it must leave the history first. Returns the rows deleted.
    """

    conversation_uuid = uuid.UUID(conversation_id)
    result = await session.execute(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation_uuid)
        .order_by(ConversationMessage.created_on)
    )
    doomed = rows_after_user_turns(list(result.scalars().all()), keep_user_turns)
    if doomed:
        await session.execute(
            delete(ConversationMessage).where(
                ConversationMessage.id.in_([row.id for row in doomed])
            )
        )
    return len(doomed)


async def attach_voice_turn_timing(
    session: AsyncSession,
    conversation_id: str,
    timing: dict[str, Any],
) -> bool:
    """Merge voice timing into the latest assistant UI transcript row.

    The row already carries the normalized frames and decisions, so timing is
    added as a metadata key instead of replacing the row or its metadata.
    """

    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except ValueError:
        logger.error(
            "Cannot attach voice timing; invalid conversation_id UUID: %s",
            conversation_id,
        )
        return False

    # IMPORTANT NOTE: voice turns are sequential, so the newest assistant
    # transcript row is the turn that just finished.
    result = await session.execute(
        select(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation_uuid,
            ConversationMessage.role == "assistant",
            ConversationMessage.message_metadata["ui_transcript"].as_boolean().is_(True),
        )
        .order_by(ConversationMessage.created_on.desc())
        .limit(1)
    )
    record = result.scalar_one_or_none()
    if record is None:
        logger.warning(
            "No assistant voice transcript to attach timing. conversation_id=%s",
            conversation_id,
        )
        return False

    metadata = dict(record.message_metadata or {})
    if "voice_turn_timing" in metadata:
        logger.warning(
            "Voice timing already attached; keeping the first turn. conversation_id=%s",
            conversation_id,
        )
        return False
    metadata["voice_turn_timing"] = timing
    record.message_metadata = metadata
    return True


async def attach_voice_call_end(
    session: AsyncSession,
    conversation_id: str,
    end: dict[str, Any],
) -> bool:
    """Merge how a voice call ended into its internal session row."""

    return await _merge_voice_history(session, conversation_id, "end", end)


async def attach_voice_call_analysis(
    session: AsyncSession,
    conversation_id: str,
    analysis: dict[str, Any],
) -> bool:
    """Merge what the AI reported about a voice call into its internal session row."""

    return await _merge_voice_history(session, conversation_id, "analysis", analysis)


async def _merge_voice_history(
    session: AsyncSession,
    conversation_id: str,
    section: str,
    values: dict[str, Any],
) -> bool:
    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except ValueError:
        logger.error(
            "Cannot attach voice call details; invalid conversation_id UUID: %s",
            conversation_id,
        )
        return False

    result = await session.execute(
        select(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation_uuid,
            ConversationMessage.message_metadata["voice_history"]["internal"]
            .as_boolean()
            .is_(True),
        )
        .order_by(ConversationMessage.created_on)
        .limit(1)
    )
    record = result.scalar_one_or_none()
    if record is None:
        return False

    metadata = dict(record.message_metadata or {})
    history = dict(metadata["voice_history"])
    history[section] = {**(history.get(section) or {}), **values}
    metadata["voice_history"] = history
    record.message_metadata = metadata
    return True


async def update_conversation_status(
    session: AsyncSession,
    conversation_id: str,
    status: str,
    *,
    audit_user_id: uuid.UUID | None = None,
) -> bool:
    """Set a conversation's status unless it already reached a terminal one."""

    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except ValueError:
        logger.error(
            "Cannot update conversation status; invalid conversation_id UUID: %s",
            conversation_id,
        )
        return False

    conversation = await session.get(Conversation, conversation_uuid)
    if conversation is None:
        logger.warning(
            "Cannot update missing conversation. conversation_id=%s",
            conversation_id,
        )
        return False
    if conversation.status in TERMINAL_CONVERSATION_STATUSES:
        return False

    conversation.status = status
    conversation.last_modified_on = datetime.now(timezone.utc)
    if audit_user_id is not None:
        conversation.last_modified_by_user_id = audit_user_id
    return True


async def touch_conversation(
    session: AsyncSession,
    conversation_id: str,
    *,
    audit_user_id: uuid.UUID | None = None,
) -> bool:
    """Refresh an active conversation's heartbeat stamp."""

    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except ValueError:
        logger.error(
            "Cannot touch conversation; invalid conversation_id UUID: %s",
            conversation_id,
        )
        return False

    values: dict[str, Any] = {"last_modified_on": datetime.now(timezone.utc)}
    if audit_user_id is not None:
        values["last_modified_by_user_id"] = audit_user_id

    result = await session.execute(
        update(Conversation)
        .where(
            Conversation.id == conversation_uuid,
            Conversation.status.notin_(TERMINAL_CONVERSATION_STATUSES),
        )
        .values(**values)
    )
    return result.rowcount > 0


async def load_messages(
    session: AsyncSession,
    conversation_id: str,
) -> list[BaseMessage]:
    """Load persisted messages for a conversation as LangChain messages."""

    try:
        conversation_uuid = uuid.UUID(conversation_id)
    except ValueError:
        logger.error(
            "Cannot load messages; invalid conversation_id UUID: %s",
            conversation_id,
        )
        return []

    result = await session.execute(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation_uuid)
        .order_by(ConversationMessage.created_on)
    )
    records = result.scalars().all()

    messages: list[BaseMessage] = []

    for record in records:
        metadata = record.message_metadata or {}

        # IMPORTANT NOTE: only the external (.NET) session carrier
        # (voice_history.internal) is skipped; per-row annotations
        # (toolArgs/interrupted) stay in history and replay normally.
        voice_history = metadata.get("voice_history")
        if isinstance(voice_history, dict) and voice_history.get("internal") is True:
            continue

        # UI transcript rows exist only to rehydrate the chat UI; they must not
        # be replayed to the model as assistant messages.
        if metadata.get("ui_transcript"):
            continue

        # IMPORTANT NOTE: human-leg rows are persisted for history and audit,
        # not replayed into the AI model's context when it resumes.
        if isinstance(metadata.get("voice_handoff_transcript"), dict):
            continue

        # IMPORTANT NOTE: system rows stored by earlier builds are instructions, not conversation, so no branch below maps them and they never replay to the model.
        message_id = metadata.get("message_id") or str(record.id)

        if record.role == "user":
            messages.append(
                HumanMessage(
                    content=record.content or "",
                    id=message_id,
                )
            )
        elif record.role == "assistant":
            messages.append(
                AIMessage(
                    content=record.content or "",
                    tool_calls=metadata.get("tool_calls") or [],
                    response_metadata=metadata.get("response_metadata") or {},
                    usage_metadata=metadata.get("usage_metadata") or None,
                    id=message_id,
                )
            )
        elif record.role == "tool":
            messages.append(
                ToolMessage(
                    content=record.content or "",
                    tool_call_id=metadata.get("tool_call_id") or "",
                    name=metadata.get("name") or "",
                    id=message_id,
                )
            )

    return messages
