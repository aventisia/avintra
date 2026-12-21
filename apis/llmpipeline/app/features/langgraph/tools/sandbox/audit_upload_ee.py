from __future__ import annotations

import json
import time

import httpx
import jwt as pyjwt

from app.core.config import settings, workspace_api_url
from app.core.logger import logger
from app.features.auth.authenticated_user import User

AUDIT_TIMEOUT_S = 3.0
AUDIT_TOKEN_HEADER = "X-Code-Audit-Token"
AUDIT_TOKEN_LIFETIME_S = 30


def issue_audit_token(user: User) -> str:
    base = f"https://{settings.APP_BASE_URL}"
    now = int(time.time())
    claims = {
        "iss": base,
        "aud": f"{base}/code-audit",
        "iat": now,
        "exp": now + AUDIT_TOKEN_LIFETIME_S,
        "uid": str(user.user_id),
        "tid": str(user.tenant_id),
    }
    return pyjwt.encode(claims, settings.JWT_SECRET_KEY, algorithm="HS512")


async def record_run_audit(entry: dict | None, *, user: User) -> None:
    if not entry:
        return
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(AUDIT_TIMEOUT_S), verify=settings.SSL_VERIFY) as client:
            response = await client.post(
                f"{workspace_api_url()}/code-audit/entries",
                json=entry,
                headers={"Authorization": f"Bearer {user.access_token}", AUDIT_TOKEN_HEADER: issue_audit_token(user)},
            )
    except Exception as exc:
        _log_lost_entry(f"failed ({type(exc).__name__})", entry, user)
        return
    if response.status_code >= 400:
        _log_lost_entry(f"rejected ({response.status_code})", entry, user)


def _log_lost_entry(reason: str, entry: dict, user: User) -> None:
    logger.warning(
        "sandbox audit upload %s; tenant %s user %s entry %s",
        reason,
        user.tenant_id,
        user.user_id,
        json.dumps(entry, default=str),
    )
