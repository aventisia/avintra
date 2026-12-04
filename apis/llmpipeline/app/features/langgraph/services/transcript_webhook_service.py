"""Compose and deliver a VoiceAgent conversation transcript to a webhook.

Delivery is a single best-effort POST with a short timeout. Every failure is
logged as a warning with the redacted host and never raised, so a webhook can
never interrupt a voice conversation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional, Sequence
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_executor import create_client
from app.features.custom_tools.url_guard import (
    UnsafeUrlError,
    resolve_public_addresses_async,
)
from app.features.langgraph.checkpoint.models import (
    Conversation,
    ConversationMessage,
)
from app.features.redaction import (
    RedactionPolicy,
    add_counts,
    redaction_summary,
)
from app.features.redaction.ai_detector import AiPiiDetector

WEBHOOK_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class _TranscriptEntry:
    role: str | None
    content: str
    message_metadata: dict[str, Any]


async def validate_webhook_url(webhook_url: str) -> str:
    """Return the URL rebuilt from validated parts, rejecting non-public hosts."""

    try:
        parts = urlsplit((webhook_url or "").strip())
        port = parts.port
    except ValueError as exc:
        raise UnsafeUrlError("Webhook URL is not a valid URL.") from exc

    host = (parts.hostname or "").lower()
    if (
        parts.scheme not in ("http", "https")
        or not parts.netloc
        or not host
        or parts.username
        or parts.password
    ):
        raise UnsafeUrlError("Webhook URL must be an absolute http or https URL.")

    await resolve_public_addresses_async(host)

    scheme = "https" if parts.scheme == "https" else "http"
    host_part = f"[{host}]" if ":" in host else host
    port_part = f":{port}" if port is not None else ""
    query = f"?{parts.query}" if parts.query else ""
    return f"{scheme}://{host_part}{port_part}{parts.path or '/'}{query}"


def _redacted_host(url: str) -> str:
    """Return only the host of ``url`` so secrets are never logged."""

    try:
        return urlsplit(url).hostname or "<unknown>"
    except ValueError:
        return "<unknown>"


def compose_transcript_payload(
    conversation: Conversation,
    messages: Sequence[ConversationMessage | _TranscriptEntry],
    redaction_policy: RedactionPolicy | None = None,
) -> dict[str, Any]:
    """Build the transcript webhook payload from a persisted conversation.

    The stored rows are expected to be redacted already; delivery-time redaction
    in ``send_transcript_webhook`` protects rows the background batcher missed.
    """

    policy = redaction_policy or RedactionPolicy()
    counts: dict[str, int] = {}
    transcript: list[dict[str, Any]] = []

    for message in messages:
        content = message.content or ""
        stored = (getattr(message, "message_metadata", None) or {}).get("redaction") or {}
        counts = add_counts(counts, stored.get("categories") or {})
        transcript.append({"role": message.role or "unknown", "content": content})

    return {
        "conversation_id": str(conversation.id),
        "ended_at": datetime.now(timezone.utc).isoformat(),
        "agent": {
            "ref_type": "Agent",
            "ref_id": str(conversation.flow_version_id),
            "ref_name": None,
        },
        "message_count": len(messages),
        "is_temp_chat": False,
        "transcript": transcript,
        "redaction": redaction_summary(counts, policy),
    }


async def deliver_transcript_webhook(
    webhook_url: str,
    payload: dict[str, Any],
    client: Optional[httpx.AsyncClient] = None,
) -> bool:
    """POST ``payload`` to ``webhook_url`` in one attempt, never raising.

    Returns True when the endpoint responded with a success status, otherwise
    False. Failures and non-success responses are logged as warnings with only
    the host recorded.
    """

    host = _redacted_host(webhook_url)

    try:
        if client is not None:
            response = await client.post(webhook_url, json=payload)
        else:
            async with create_client() as owned_client:
                response = await owned_client.post(
                    webhook_url,
                    json=payload,
                    timeout=WEBHOOK_TIMEOUT_SECONDS,
                )
    except Exception as exc:
        logger.warning(
            "Transcript webhook delivery failed | host=%s error=%s",
            host,
            exc,
        )
        return False

    if not response.is_success:
        logger.warning(
            "Transcript webhook returned a non-success status | host=%s status=%s",
            host,
            response.status_code,
        )
        return False

    return True


async def send_transcript_webhook(
    db_session: AsyncSession,
    conversation_id: str,
    webhook_url: str,
    user: User,
    redaction: dict[str, Any] | None = None,
) -> bool:
    """Load an owned conversation transcript and deliver it to ``webhook_url``."""

    try:
        conversation_uuid = conversation_id
        import uuid as _uuid

        conversation_uuid = _uuid.UUID(conversation_id)
    except ValueError:
        logger.warning(
            "Transcript webhook skipped; invalid conversation id | conversation_id=%s",
            conversation_id,
        )
        return False

    result = await db_session.execute(
        select(Conversation).where(
            Conversation.id == conversation_uuid,
            Conversation.tenant_id == user.tenant_id,
            Conversation.user_id == user.user_id,
        )
    )
    conversation = result.scalar_one_or_none()
    if conversation is None:
        logger.warning(
            "Transcript webhook skipped; conversation not found or access denied | conversation_id=%s tenant_id=%s user_id=%s",
            conversation_id,
            user.tenant_id,
            user.user_id,
        )
        return False

    message_result = await db_session.execute(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation_uuid)
        .order_by(ConversationMessage.created_on)
    )
    messages = [
        record
        for record in message_result.scalars().all()
        if not (record.message_metadata or {}).get("ui_transcript")
    ]

    policy = RedactionPolicy.from_settings(redaction)
    entries = await _redact_for_delivery(messages, policy, user, conversation_id)
    if entries is None:
        return False
    payload = compose_transcript_payload(conversation, entries, policy)
    return await deliver_transcript_webhook(webhook_url, payload)


async def _redact_for_delivery(
    messages: Sequence[ConversationMessage],
    policy: RedactionPolicy,
    user: User,
    conversation_id: str,
) -> list[_TranscriptEntry] | None:
    """Return redacted entries, or None when delivery must be skipped.

    Rows the background batcher has not reached yet are still on disk raw; the
    webhook never ships them without a detection pass.
    """

    entries = [
        _TranscriptEntry(
            record.role,
            record.content or "",
            dict(record.message_metadata)
            if isinstance(record.message_metadata, dict)
            else {},
        )
        for record in messages
    ]
    if not policy.transcript_enabled or not policy.categories:
        return entries
    if policy.ai is None:
        logger.warning(
            "Transcript webhook skipped; redaction needs a model | conversation_id=%s",
            conversation_id,
        )
        return None

    detector = AiPiiDetector(
        policy.ai,
        user,
        categories=policy.ai_categories,
        mode=policy.mode,
        ref_id=conversation_id,
    )
    try:
        results = await detector.redact([entry.content for entry in entries])
    except Exception as exc:
        logger.warning(
            "Transcript webhook skipped; delivery redaction failed | conversation_id=%s error=%s",
            conversation_id,
            type(exc).__name__,
        )
        return None

    return [
        _TranscriptEntry(
            entry.role,
            result.content,
            _with_redaction_counts(entry.message_metadata, result.counts),
        )
        for entry, result in zip(entries, results)
    ]


def _with_redaction_counts(
    metadata: dict[str, Any], counts: dict[str, int]
) -> dict[str, Any]:
    if not counts:
        return metadata
    existing = metadata.get("redaction")
    existing = existing if isinstance(existing, dict) else {}
    categories = dict(existing.get("categories") or {})
    for category, count in counts.items():
        categories[category] = categories.get(category, 0) + count
    return {**metadata, "redaction": {**existing, "categories": categories}}
