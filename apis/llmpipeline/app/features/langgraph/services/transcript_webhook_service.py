"""Compose and deliver a VoiceAgent conversation transcript to a webhook.

Delivery is signed with HMAC-SHA256 over ``<timestamp>.<body>`` and retried a
bounded number of times with the same idempotency key. Every failure is logged
as a warning with the redacted host and never raised, so a webhook can never
interrupt a voice conversation.

A receiver verifies a request with the configured signing secret::

    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    valid = hmac.compare_digest(expected, request.headers["X-Avintra-Signature"])

Compare the raw request body bytes before parsing JSON, reject stale
``X-Avintra-Timestamp`` values, and deduplicate on
``X-Avintra-Idempotency-Key`` so a retried 5xx delivery is processed once.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional, Sequence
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
    apply_updates,
    needs_redaction,
    redacted_update,
    redaction_summary,
    search_text,
    snapshot_env_type,
    snapshot_policy,
)
from app.features.redaction.ai_detector import AiPiiDetector

WEBHOOK_TIMEOUT_SECONDS = 15.0
WEBHOOK_MAX_ATTEMPTS = 3
WEBHOOK_RETRY_BACKOFF_SECONDS = (0.5, 1.5)
WEBHOOK_TIMESTAMP_HEADER = "X-Avintra-Timestamp"
WEBHOOK_SIGNATURE_HEADER = "X-Avintra-Signature"
WEBHOOK_IDEMPOTENCY_HEADER = "X-Avintra-Idempotency-Key"
_RETRYABLE_STATUS_CODES = frozenset({408, 429})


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
        metadata = getattr(message, "message_metadata", None) or {}
        stored = metadata.get("redaction") or {}
        counts = add_counts(counts, stored.get("categories") or {})
        entry: dict[str, Any] = {"role": message.role or "unknown", "content": content}
        agent = metadata.get("agent")
        if isinstance(agent, dict) and agent:
            entry["agent"] = agent
        voice_turn_id = metadata.get("voice_turn_id")
        if isinstance(voice_turn_id, int):
            entry["voice_turn_id"] = voice_turn_id
        voice_handover = metadata.get("voice_handover")
        if isinstance(voice_handover, dict) and voice_handover:
            entry["voice_handover"] = voice_handover
        voice_speaker = metadata.get("voice_speaker")
        if isinstance(voice_speaker, str) and voice_speaker:
            entry["voice_speaker"] = voice_speaker
        voice_handoff_transcript = metadata.get("voice_handoff_transcript")
        if isinstance(voice_handoff_transcript, dict) and voice_handoff_transcript:
            entry["voice_handoff_transcript"] = voice_handoff_transcript
        if metadata.get("human_handoff") is True:
            entry["human_handoff"] = True
        voice_handoff_transfer_id = metadata.get("voice_handoff_transfer_id")
        if isinstance(voice_handoff_transfer_id, str) and voice_handoff_transfer_id:
            entry["voice_handoff_transfer_id"] = voice_handoff_transfer_id
        voice_timing = metadata.get("voice_turn_timing")
        if isinstance(voice_timing, dict) and voice_timing:
            entry["voice_turn_timing"] = voice_timing
        # IMPORTANT NOTE: redacted per-row annotations stay in the payload while
        # their PII counts stay in the redaction summary; the internal session
        # carrier never reaches here because send_transcript_webhook filters it.
        voice_history = metadata.get("voice_history")
        if isinstance(voice_history, dict) and voice_history.get("kind") == "annotations":
            annotations: dict[str, Any] = {}
            tool_args = voice_history.get("toolArgs")
            if isinstance(tool_args, dict) and tool_args:
                annotations["toolArgs"] = tool_args
            if voice_history.get("interrupted") is True:
                annotations["interrupted"] = True
            if annotations:
                entry["voice_history"] = annotations
        transcript.append(entry)

    has_handover = any("voice_handover" in entry for entry in transcript)
    has_timing = any("voice_turn_timing" in entry for entry in transcript)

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
        "voice": {
            "has_handover_markers": has_handover,
            "has_turn_timing": has_timing,
        },
        "redaction": redaction_summary(counts, policy),
    }


def sign_transcript_webhook(secret: str, timestamp: str, body: bytes) -> str:
    """Return the ``sha256=<hex>`` signature for ``timestamp.body``."""

    digest = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("utf-8") + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def verify_transcript_webhook_signature(
    secret: str,
    timestamp: str,
    body: bytes,
    signature: str,
    *,
    max_age_seconds: int | None = None,
    now: float | None = None,
) -> bool:
    """Verify a signature in constant time, optionally rejecting a stale timestamp."""

    if not secret or not signature:
        return False
    if max_age_seconds is not None:
        try:
            sent_at = int(timestamp)
        except (TypeError, ValueError):
            return False
        current = time.time() if now is None else now
        if abs(current - sent_at) > max_age_seconds:
            return False
    expected = sign_transcript_webhook(secret, timestamp, body)
    provided = signature.strip()
    if not provided.startswith("sha256="):
        provided = f"sha256={provided}"
    return hmac.compare_digest(expected, provided)


def _webhook_body(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        separators=(",", ":"),
        sort_keys=True,
        default=str,
    ).encode("utf-8")


def _default_idempotency_key(payload: dict[str, Any], body: bytes) -> str:
    conversation_id = payload.get("conversation_id")
    if conversation_id:
        return f"voice-transcript-{conversation_id}"
    return f"voice-transcript-{hashlib.sha256(body).hexdigest()}"


def _is_retryable_status(status_code: int) -> bool:
    return status_code >= 500 or status_code in _RETRYABLE_STATUS_CODES


async def deliver_transcript_webhook(
    webhook_url: str,
    payload: dict[str, Any],
    client: Optional[httpx.AsyncClient] = None,
    *,
    secret: str | None = None,
    idempotency_key: str | None = None,
    sleep: Callable[[float], Awaitable[Any]] | None = None,
) -> bool:
    """POST a signed ``payload`` with bounded retries, never raising.

    Every attempt carries a fresh timestamp and signature plus the same
    idempotency key so a retried 5xx response is deduplicated by the receiver.
    A delivery without a signing secret is skipped rather than sent unsigned.
    """

    host = _redacted_host(webhook_url)
    normalized_secret = (secret or "").strip()
    if not normalized_secret:
        logger.warning(
            "Transcript webhook skipped; signing secret is not configured | host=%s",
            host,
        )
        return False

    body = _webhook_body(payload)
    key = idempotency_key or _default_idempotency_key(payload, body)
    sleep_fn = sleep or asyncio.sleep

    for attempt in range(1, WEBHOOK_MAX_ATTEMPTS + 1):
        timestamp = str(int(time.time()))
        headers = {
            "Content-Type": "application/json",
            WEBHOOK_TIMESTAMP_HEADER: timestamp,
            WEBHOOK_SIGNATURE_HEADER: sign_transcript_webhook(
                normalized_secret, timestamp, body
            ),
            WEBHOOK_IDEMPOTENCY_HEADER: key,
        }
        try:
            if client is not None:
                response = await client.post(
                    webhook_url, content=body, headers=headers
                )
            else:
                async with create_client() as owned_client:
                    response = await owned_client.post(
                        webhook_url,
                        content=body,
                        headers=headers,
                        timeout=WEBHOOK_TIMEOUT_SECONDS,
                    )
        except Exception as exc:
            if attempt < WEBHOOK_MAX_ATTEMPTS:
                logger.warning(
                    "Transcript webhook delivery failed; retrying | host=%s attempt=%s error=%s",
                    host,
                    attempt,
                    exc,
                )
                await sleep_fn(WEBHOOK_RETRY_BACKOFF_SECONDS[attempt - 1])
                continue
            logger.warning(
                "Transcript webhook delivery failed | host=%s attempts=%s error=%s",
                host,
                attempt,
                exc,
            )
            return False

        if response.is_success:
            return True

        if _is_retryable_status(response.status_code) and attempt < WEBHOOK_MAX_ATTEMPTS:
            logger.warning(
                "Transcript webhook returned a retryable status; retrying | host=%s status=%s attempt=%s",
                host,
                response.status_code,
                attempt,
            )
            await sleep_fn(WEBHOOK_RETRY_BACKOFF_SECONDS[attempt - 1])
            continue

        logger.warning(
            "Transcript webhook returned a non-success status | host=%s status=%s attempts=%s",
            host,
            response.status_code,
            attempt,
        )
        return False

    return False


async def send_transcript_webhook(
    db_session: AsyncSession,
    conversation_id: str,
    webhook_url: str,
    user: User,
    redaction: dict[str, Any] | None = None,
    webhook_secret: str | None = None,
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
    messages: list[ConversationMessage] = []
    for record in message_result.scalars().all():
        metadata = record.message_metadata or {}
        if metadata.get("ui_transcript"):
            continue
        # IMPORTANT NOTE: only the external (.NET) session carrier
        # (voice_history.internal) is skipped; per-row annotations
        # (toolArgs/interrupted) are delivered as transcript rows.
        voice_history = metadata.get("voice_history")
        if isinstance(voice_history, dict) and voice_history.get("internal") is True:
            continue
        messages.append(record)

    policy = RedactionPolicy.from_settings(redaction)
    entries = await _redact_for_delivery(
        db_session,
        messages,
        policy,
        user,
        conversation_id,
    )
    if entries is None:
        return False
    payload = compose_transcript_payload(conversation, entries, policy)
    return await deliver_transcript_webhook(
        webhook_url, payload, secret=webhook_secret
    )


async def _redact_for_delivery(
    db_session: AsyncSession,
    messages: Sequence[ConversationMessage],
    policy: RedactionPolicy,
    user: User,
    conversation_id: str,
) -> list[_TranscriptEntry] | None:
    """Redact, persist, and return entries; None when delivery must be skipped.

    A row stays hidden until the model pass stores its redacted text. Rows the
    background batcher already finished are read as stored; rows it missed (a
    crash, or an older call) are redacted here and saved before delivery.
    """

    targets = [
        record
        for record in messages
        if needs_redaction(record.message_metadata, policy)
    ]
    if not targets:
        return [
            _TranscriptEntry(
                record.role,
                record.content or "",
                _metadata_of(record),
            )
            for record in messages
        ]

    updates = {}
    for group in _policy_groups(targets):
        effective = snapshot_policy(group[0].message_metadata) or policy
        if not effective.ai_active:
            logger.warning(
                "Transcript webhook skipped; redaction needs a model | conversation_id=%s",
                conversation_id,
            )
            return None

        group_user = user.model_copy(
            update={"env_type": snapshot_env_type(group[0].message_metadata)}
        )
        detector = AiPiiDetector(
            effective.ai,
            group_user,
            categories=effective.ai_categories,
            mode=effective.mode,
            ref_id=conversation_id,
        )
        detectable: list[tuple[Any, str]] = []
        blank: list[Any] = []
        for record in group:
            text = search_text(record.content or "", record.message_metadata)
            if text:
                detectable.append((record, text))
            else:
                blank.append(record)
        try:
            results = (
                await detector.redact([text for _record, text in detectable])
                if detectable
                else []
            )
        except Exception as exc:
            logger.warning(
                "Transcript webhook skipped; delivery redaction failed | conversation_id=%s error=%s",
                conversation_id,
                type(exc).__name__,
            )
            return None

        for record in blank:
            updates[record.id] = redacted_update(
                record.id,
                record.conversation_id,
                record.content or "",
                record.message_metadata,
                (),
                effective,
            )
        for (record, _text), result in zip(detectable, results):
            updates[record.id] = redacted_update(
                record.id,
                record.conversation_id,
                record.content or "",
                record.message_metadata,
                result.values,
                effective,
            )

    # IMPORTANT NOTE: a stale update loses its content guard, so that row stays
    # hidden and the next delivery attempt retries it instead of showing it raw.
    await apply_updates(db_session, updates.values())
    await db_session.commit()

    entries: list[_TranscriptEntry] = []
    for record in messages:
        update = updates.get(record.id)
        if update is None:
            entries.append(
                _TranscriptEntry(
                    record.role,
                    record.content or "",
                    _metadata_of(record),
                )
            )
            continue
        metadata = _metadata_of(record)
        metadata.update(update.patch)
        entries.append(_TranscriptEntry(record.role, update.content, metadata))
    return entries


def _policy_groups(
    messages: Sequence[ConversationMessage],
) -> list[list[ConversationMessage]]:
    groups: dict[tuple[str, str], list[ConversationMessage]] = {}
    for record in messages:
        key = (
            repr(snapshot_policy(record.message_metadata)),
            snapshot_env_type(record.message_metadata),
        )
        groups.setdefault(key, []).append(record)
    return list(groups.values())


def _metadata_of(record: ConversationMessage) -> dict[str, Any]:
    metadata = record.message_metadata
    return dict(metadata) if isinstance(metadata, dict) else {}
