"""Worker credential minted for one dispatched voice session.

The token keeps the caller's platform identity so the worker can fetch the S2
settings from WorkspaceAPIs, and repeats the session binding from the dispatch
metadata so a credential replayed onto another job is rejected. It carries no
browser token or provider key.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt

from app.core.config import settings
from app.core.jwt_helper import voice_worker_audience
from app.features.auth.authenticated_user import User

from .schemas import VoiceSessionError

WORKER_TOKEN_SCOPE = "voice-worker"
MAX_CALL_DURATION_SECONDS = 3600.0
DEFAULT_WORKER_TOKEN_TTL_SECONDS = 7200
RECOVERY_TOKEN_TTL_SECONDS = 300


def _worker_token_ttl_seconds() -> int:
    raw = os.getenv("VOICE_WORKER_TOKEN_TTL_SECONDS")
    try:
        value = int(raw) if raw else DEFAULT_WORKER_TOKEN_TTL_SECONDS
    except ValueError:
        return DEFAULT_WORKER_TOKEN_TTL_SECONDS
    return value if value > 0 else DEFAULT_WORKER_TOKEN_TTL_SECONDS


WORKER_TOKEN_TTL_SECONDS = _worker_token_ttl_seconds()


def issue_worker_token(
    user: User,
    *,
    room_name: str,
    flow_version_id: UUID | str,
    flow_id: UUID | str,
    conversation_id: UUID | str,
    mode: str,
    recording_enabled: bool = False,
    ttl_seconds: int = WORKER_TOKEN_TTL_SECONDS,
) -> str:
    """Mints the worker's credential for one caller and session, valid for the longest call."""

    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "uid": str(user.user_id),
            "tntid": str(user.tenant_id),
            "uname": user.username,
            "email": user.email,
            "scope": WORKER_TOKEN_SCOPE,
            "flow_version_id": str(flow_version_id),
            "flow_id": str(flow_id),
            "conversation_id": str(conversation_id),
            "room_name": room_name,
            "mode": mode,
            "recording_enabled": recording_enabled,
            # IMPORTANT NOTE: the pre-rename claim, kept for one release so a
            # worker on the previous release still accepts an in-flight dispatch.
            "recording_consent": recording_enabled,
            "space_id": user.space_id or "",
            "env_type": user.env_type,
            "iss": _issuer(),
            "aud": voice_worker_audience(),
            "iat": now,
            "exp": now + timedelta(seconds=ttl_seconds),
        },
        settings.JWT_SECRET_KEY,
        algorithm="HS512",
    )


def issue_recovery_token(
    user: User,
    *,
    conversation_id: UUID | str,
    ttl_seconds: int = RECOVERY_TOKEN_TTL_SECONDS,
) -> str:
    """Mints a short-lived worker credential that may finish an active call's redaction.

    It carries only the identity and conversation binding the vault check and the
    call guard read, so it cannot open another call or reach a user endpoint.
    """

    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "uid": str(user.user_id),
            "tntid": str(user.tenant_id),
            "uname": user.username,
            "email": user.email,
            "scope": WORKER_TOKEN_SCOPE,
            "conversation_id": str(conversation_id),
            "space_id": user.space_id or "",
            "env_type": user.env_type,
            "iss": _issuer(),
            "aud": voice_worker_audience(),
            "iat": now,
            "exp": now + timedelta(seconds=ttl_seconds),
        },
        settings.JWT_SECRET_KEY,
        algorithm="HS512",
    )


def verify_worker_token(token: str) -> dict:
    """Decodes a worker credential, raising ``jwt.InvalidTokenError`` unless it is ours."""

    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=["HS512"],
        audience=voice_worker_audience(),
        issuer=_issuer(),
    )
    if payload.get("scope") != WORKER_TOKEN_SCOPE:
        raise jwt.InvalidTokenError("Worker credential scope is invalid.")
    return payload


def _issuer() -> str:
    if not settings.APP_BASE_URL.strip() or not settings.JWT_SECRET_KEY.strip():
        raise VoiceSessionError("Voice sessions are not configured.")
    return f"https://{settings.APP_BASE_URL.strip()}"
