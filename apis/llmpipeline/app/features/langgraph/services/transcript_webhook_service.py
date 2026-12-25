"""Compose and deliver a VoiceAgent transcript-ready notification to a webhook.

Each request is a single best-effort HTTP attempt made after the call ends. The
event carries call metadata only; transcript content is never loaded or sent.
Failures are ignored; there is no retry, backoff, delivery record, or status
persistence.

Signing contract when a secret is set::

    timestamp = str(int(time.time()))
    expected = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    header = f"t={timestamp},v1={expected}"

Receivers parse ``t`` and ``v1`` from the ``X-Lyzr-Signature`` header and
recompute HMAC-SHA256 over ``f"{timestamp}.".encode("utf-8") + raw_body`` with
the shared secret. Headers on every delivery:

- ``X-Lyzr-Event``: ``transcript.ready``
- ``X-Lyzr-Delivery-Id``: one unique delivery identifier
- ``X-Avintra-Idempotency-Key``: ``voice-transcript-<conversationId>``, stable for
  one conversation
- ``X-Lyzr-Signature``: ``t=<Unix seconds>,v1=<hex>`` when a signing secret is
  set; absent when the flow has no signing secret (unsigned delivery)

The notification body carries ``event`` (``transcript.ready``), ``phase``
(``final``), ``final`` (true), ``conversation_id``, ``room_name``, ``call_type``,
``agent`` identity, ``mode`` (``test`` for draft calls, ``live`` for published
calls), ``created_at``, and ``ended_at``. Receivers verify the raw request body
bytes before parsing JSON, reject stale timestamps parsed from ``t`` (a small
tolerance such as 5 minutes), and deduplicate on the idempotency key. Redirects
are never followed; a 3xx response is a terminal ``redirect_blocked`` failure,
and private/internal targets are rejected on every call. Every failure is logged
with the target host only and returned as a structured outcome, never raised.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Optional
from urllib.parse import urlsplit
import uuid as _uuid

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
from app.features.langgraph.checkpoint.models import Conversation

WEBHOOK_TIMEOUT_SECONDS = 15.0
WEBHOOK_SIGNATURE_HEADER = "X-Lyzr-Signature"
WEBHOOK_EVENT_HEADER = "X-Lyzr-Event"
WEBHOOK_DELIVERY_ID_HEADER = "X-Lyzr-Delivery-Id"
WEBHOOK_IDEMPOTENCY_HEADER = "X-Avintra-Idempotency-Key"
TRANSCRIPT_READY_EVENT = "transcript.ready"
TRANSCRIPT_FINAL_PHASE = "final"
_RETRYABLE_STATUS_CODES = frozenset({408, 429})
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_MAX_SIGNATURE_TIMESTAMP_DIGITS = 20
_CALL_TYPE_BY_VOICE_SOURCE = {
    "studio": "studio",
    "phoneinbound": "phone_inbound",
    "phone_inbound": "phone_inbound",
    "phoneoutbound": "phone_outbound",
    "phone_outbound": "phone_outbound",
    "widget": "widget",
}


@dataclass(frozen=True)
class WebhookDeliveryOutcome:
    """Structured single-attempt delivery result."""

    delivered: bool
    outcome: str
    http_status: int | None = None
    error_code: str | None = None

    def as_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"delivered": self.delivered, "outcome": self.outcome}
        if self.http_status is not None:
            body["http_status"] = self.http_status
        if self.error_code is not None:
            body["error_code"] = self.error_code
        return body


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


def _normalize_mode(mode: str | None) -> str:
    return "test" if str(mode or "").strip().lower() == "test" else "live"


def _normalize_timestamp(value: Any) -> str | None:
    if isinstance(value, datetime):
        effects = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return effects.astimezone(timezone.utc).isoformat()
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _normalize_ended_at(ended_at: Any) -> str:
    return _normalize_timestamp(ended_at) or datetime.now(timezone.utc).isoformat()


def _normalize_call_type(voice_source: Any) -> str:
    value = str(voice_source or "studio").strip().lower().replace("-", "_").replace(" ", "_")
    return _CALL_TYPE_BY_VOICE_SOURCE.get(value, "studio")


def _normalize_agent_identity(
    conversation: Conversation,
    agent_identity: Mapping[str, Any] | None,
) -> dict[str, str] | None:
    if not isinstance(agent_identity, Mapping):
        return None
    version_id = agent_identity.get("versionId") or agent_identity.get("version_id")
    return {
        "id": str(agent_identity.get("id") or ""),
        "name": str(agent_identity.get("name") or ""),
        "versionId": str(version_id or conversation.flow_version_id or ""),
    }


def compose_transcript_ready_payload(
    conversation: Conversation,
    *,
    ended_at: Any = None,
    agent_identity: Mapping[str, Any] | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    """Build the deterministic transcript-ready notification from call metadata."""

    ended_at_value = _normalize_ended_at(ended_at)
    created_at_value = (
        _normalize_timestamp(getattr(conversation, "created_on", None)) or ended_at_value
    )
    conversation_id = str(conversation.id)
    identity = _normalize_agent_identity(conversation, agent_identity)
    if identity is not None:
        agent_payload: dict[str, Any] = {
            "ref_type": "Agent",
            "ref_id": identity["versionId"],
            "ref_name": identity["name"],
            "id": identity["id"],
            "name": identity["name"],
            "versionId": identity["versionId"],
        }
    else:
        agent_payload = {
            "ref_type": "Agent",
            "ref_id": str(conversation.flow_version_id),
            "ref_name": None,
        }

    return {
        "event": TRANSCRIPT_READY_EVENT,
        "phase": TRANSCRIPT_FINAL_PHASE,
        "final": True,
        "conversation_id": conversation_id,
        "room_name": f"voice-{conversation_id}",
        "call_type": _normalize_call_type(getattr(conversation, "voice_source", None)),
        "agent": agent_payload,
        "mode": _normalize_mode(mode),
        "created_at": created_at_value,
        "ended_at": ended_at_value,
    }


def sign_transcript_webhook(secret: str, timestamp: str, body: bytes) -> str:
    """Return the hex HMAC-SHA256 digest for ``<timestamp>.<raw body>``."""

    return hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("utf-8") + b"." + body,
        hashlib.sha256,
    ).hexdigest()


def _signature_header(timestamp: str, digest: str) -> str:
    return f"t={timestamp},v1={digest}"


def _parse_signature_header(signature: str) -> tuple[str, list[str]] | None:
    timestamp: str | None = None
    digests: list[str] = []
    for part in (signature or "").split(","):
        key, separator, value = part.strip().partition("=")
        if not separator:
            continue
        key = key.strip()
        value = value.strip()
        if key == "t":
            if not (value.isascii() and value.isdigit()):
                return None
            if len(value) > _MAX_SIGNATURE_TIMESTAMP_DIGITS:
                return None
            timestamp = value
        elif (
            key == "v1"
            and value
            and value.isascii()
            and all(char in _HEX_DIGITS for char in value)
        ):
            digests.append(value)
    if timestamp is None or not digests:
        return None
    return timestamp, digests


def verify_transcript_webhook_signature(
    secret: str,
    body: bytes,
    signature: str,
    *,
    max_age_seconds: int | None = None,
    now: float | None = None,
) -> bool:
    """Verify an ``X-Lyzr-Signature`` header in constant time, optionally rejecting a stale timestamp."""

    if not secret or not signature:
        return False
    parsed = _parse_signature_header(signature)
    if parsed is None:
        return False
    timestamp, digests = parsed
    if max_age_seconds is not None:
        current = time.time() if now is None else now
        if abs(current - int(timestamp)) > max_age_seconds:
            return False
    expected = sign_transcript_webhook(secret, timestamp, body)
    return any(hmac.compare_digest(expected, digest) for digest in digests)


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
) -> WebhookDeliveryOutcome:
    """POST one notification ``payload``, signed when a secret is set, never following redirects or raising.

    Without a signing secret the delivery is sent unsigned; a configured secret
    is used exactly as provided (no trimming) and adds
    ``X-Lyzr-Signature: t=<timestamp>,v1=<hex>`` with HMAC-SHA256 over
    ``<timestamp>.<raw body>``.
    """

    host = _redacted_host(webhook_url)
    normalized_secret = secret or ""
    body = _webhook_body(payload)
    key = idempotency_key or _default_idempotency_key(payload, body)
    headers = {
        "Content-Type": "application/json",
        WEBHOOK_EVENT_HEADER: TRANSCRIPT_READY_EVENT,
        WEBHOOK_DELIVERY_ID_HEADER: _uuid.uuid4().hex,
        WEBHOOK_IDEMPOTENCY_HEADER: key,
    }
    if normalized_secret:
        timestamp = str(int(time.time()))
        headers[WEBHOOK_SIGNATURE_HEADER] = _signature_header(
            timestamp,
            sign_transcript_webhook(normalized_secret, timestamp, body),
        )

    try:
        if client is not None:
            response = await client.post(
                webhook_url,
                content=body,
                headers=headers,
                follow_redirects=False,
            )
        else:
            # IMPORTANT NOTE: the pinned public-host transport revalidates the
            # DNS answer at connect time, and redirects stay disabled.
            async with create_client() as owned_client:
                response = await owned_client.post(
                    webhook_url,
                    content=body,
                    headers=headers,
                    timeout=WEBHOOK_TIMEOUT_SECONDS,
                    follow_redirects=False,
                )
    except UnsafeUrlError:
        logger.warning(
            "Transcript webhook blocked unsafe target | host=%s",
            host,
        )
        return WebhookDeliveryOutcome(False, "terminal", error_code="blocked_target")
    except httpx.TimeoutException:
        logger.warning(
            "Transcript webhook timed out | host=%s",
            host,
        )
        return WebhookDeliveryOutcome(False, "retryable", error_code="timeout")
    except Exception as exc:
        logger.warning(
            "Transcript webhook transport failed | host=%s error=%s",
            host,
            type(exc).__name__,
        )
        return WebhookDeliveryOutcome(False, "retryable", error_code="transport_error")

    status = response.status_code
    if response.is_success:
        return WebhookDeliveryOutcome(True, "delivered", http_status=status)
    if 300 <= status < 400:
        logger.warning(
            "Transcript webhook redirected; redirects are not followed | host=%s status=%s",
            host,
            status,
        )
        return WebhookDeliveryOutcome(
            False, "terminal", http_status=status, error_code="redirect_blocked"
        )
    if _is_retryable_status(status):
        logger.warning(
            "Transcript webhook returned a temporary status | host=%s status=%s",
            host,
            status,
        )
        return WebhookDeliveryOutcome(
            False, "retryable", http_status=status, error_code="http_retryable"
        )
    logger.warning(
        "Transcript webhook returned a terminal rejection | host=%s status=%s",
        host,
        status,
    )
    return WebhookDeliveryOutcome(
        False, "terminal", http_status=status, error_code="http_client_error"
    )


async def send_transcript_webhook(
    db_session: AsyncSession,
    conversation_id: str,
    webhook_url: str,
    user: User,
    webhook_secret: str | None = None,
    *,
    ended_at: Any = None,
    agent_identity: Mapping[str, Any] | None = None,
    mode: str | None = None,
    idempotency_key: str | None = None,
) -> WebhookDeliveryOutcome:
    """Load an owned conversation's call metadata and send one transcript-ready notification."""

    try:
        conversation_uuid = _uuid.UUID(conversation_id)
    except ValueError:
        logger.warning(
            "Transcript webhook skipped; invalid conversation id | conversation_id=%s",
            conversation_id,
        )
        return WebhookDeliveryOutcome(False, "terminal", error_code="invalid_conversation")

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
        return WebhookDeliveryOutcome(False, "terminal", error_code="conversation_not_found")

    payload = compose_transcript_ready_payload(
        conversation,
        ended_at=ended_at,
        agent_identity=agent_identity,
        mode=mode,
    )
    return await deliver_transcript_webhook(
        webhook_url,
        payload,
        secret=webhook_secret,
        idempotency_key=idempotency_key or f"voice-transcript-{conversation_uuid}",
    )
