from __future__ import annotations

import asyncio
import json
import time
from uuid import uuid4

import httpx
import jwt as pyjwt

from app.core.config import settings, workspace_api_url
from app.core.logger import logger
from app.features.auth.authenticated_user import User

AUDIT_TIMEOUT_S = 3.0
AUDIT_TOKEN_HEADER = "X-Code-Audit-Token"
AUDIT_TOKEN_LIFETIME_S = 30
AUDIT_RETRY_DELAYS_S = (0, 2, 10, 30)
MAX_QUEUED_AUDITS = 1000

_pending: set[asyncio.Task] = set()


def issue_audit_token(user: User) -> str:
    return issue_workspace_token(user, "code-audit")


def workspace_auth_headers(user: User) -> dict[str, str]:
    """The person's sign-in and space; without the space the Workspace API reads and writes Central."""

    headers = {"Authorization": f"Bearer {user.access_token}"}
    if user.space_id:
        headers["X-Space-Id"] = user.space_id
    return headers


def issue_workspace_token(user: User, audience: str) -> str:
    """A short-lived token proving the LLM Pipeline sent the call, not the user's browser."""

    base = f"https://{settings.APP_BASE_URL}"
    now = int(time.time())
    claims = {
        "iss": base,
        "aud": f"{base}/{audience}",
        "iat": now,
        "exp": now + AUDIT_TOKEN_LIFETIME_S,
        "uid": str(user.user_id),
        "tid": str(user.tenant_id),
    }
    return pyjwt.encode(claims, settings.JWT_SECRET_KEY, algorithm="HS512")


def queue_run_audit(entry: dict | None, *, user: User) -> None:
    if not entry:
        return
    entry = {**entry, "entry_id": str(uuid4())}
    if len(_pending) >= MAX_QUEUED_AUDITS:
        _log_lost_entry("queue_full", entry, user)
        return
    task = asyncio.get_running_loop().create_task(_upload_with_retry(entry, user))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def wait_for_pending_audits() -> None:
    while _pending:
        await asyncio.gather(*_pending, return_exceptions=True)


async def wait_up_to_for_pending_audits(timeout_s: float) -> None:
    """Waits for the queued uploads before a call's process ends, without cancelling the ones still going."""

    if _pending:
        await asyncio.wait(set(_pending), timeout=timeout_s)


async def _upload_with_retry(entry: dict, user: User) -> None:
    reason = "unknown"
    for attempt, delay in enumerate(AUDIT_RETRY_DELAYS_S, start=1):
        if delay:
            await asyncio.sleep(delay)
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(AUDIT_TIMEOUT_S), verify=settings.SSL_VERIFY) as client:
                response = await client.post(
                    f"{workspace_api_url()}/code-audit/entries",
                    json=entry,
                    headers={**workspace_auth_headers(user), AUDIT_TOKEN_HEADER: issue_audit_token(user)},
                )
        except Exception as exc:
            reason = f"failed_{type(exc).__name__}"
            continue
        if response.status_code < 400:
            return
        reason = f"rejected_{response.status_code}"
        if not _is_retryable(response):
            break
    _log_lost_entry(f"{reason}_after_{attempt}_attempts", entry, user)


def _is_retryable(response: httpx.Response) -> bool:
    if response.status_code == 429:
        return "retry-after" in response.headers
    return response.status_code >= 500


def _log_lost_entry(reason: str, entry: dict, user: User) -> None:
    logger.warning(
        "sandbox audit upload sandbox_audit_entry_lost reason=%s; tenant %s user %s entry %s",
        reason,
        user.tenant_id,
        user.user_id,
        json.dumps(entry, default=str),
    )
