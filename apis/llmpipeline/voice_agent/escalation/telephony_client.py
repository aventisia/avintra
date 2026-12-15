"""WorkspaceAPIs client for one escalation human leg.

Every call carries the worker credential minted for this conversation, and the
service re-checks that the credential is bound to the conversation, so one
worker cannot start a transfer for another call.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.core.config import workspace_api_url
from app.core.http_clients import async_httpx_client
from app.core.logger import logger

from ..metadata import VoiceJobClaims

_TRANSFER_TIMEOUT_SECONDS = 15
WORKER_AUTH_FAILED = "worker_auth_failed"


@dataclass(frozen=True)
class TransferStart:
    code: str
    transfer_token: str | None = None
    transfer_id: str | None = None
    call_sid: str | None = None


def _headers(claims: VoiceJobClaims) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {claims.worker_token}",
        "X-Env-Type": claims.env_type,
    }
    if claims.space_id:
        headers["X-Space-Id"] = claims.space_id
    return headers


async def _post(claims: VoiceJobClaims, path: str, payload: dict) -> dict | None:
    try:
        response = await async_httpx_client().post(
            f"{workspace_api_url()}/assist/voice/telephony/{path}",
            headers=_headers(claims),
            json=payload,
            timeout=_TRANSFER_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as error:
        logger.warning(
            "[voice-agent] telephony request failed path=%s error=%s",
            path,
            type(error).__name__,
        )
        return None

    if response.status_code in (401, 403):
        logger.warning(
            "[voice-agent] telephony worker auth failed path=%s status=%s",
            path,
            response.status_code,
        )
        return {"code": WORKER_AUTH_FAILED}

    if not response.is_success:
        logger.warning(
            "[voice-agent] telephony request rejected path=%s status=%s",
            path,
            response.status_code,
        )
        return None

    try:
        body = response.json()
    except ValueError:
        return None
    data = body.get("data") if isinstance(body, dict) else None
    return data if isinstance(data, dict) else None


class TelephonyClient:
    """Start and cancel one escalation human leg."""

    def __init__(self, claims: VoiceJobClaims) -> None:
        self._claims = claims

    async def start(
        self,
        *,
        rule_id: str,
        destination_type: str,
        destination: str,
        dtmf: str | None,
        summary: str,
        caller_identity: str,
    ) -> TransferStart:
        data = await _post(
            self._claims,
            "transfer",
            {
                "conversationId": self._claims.conversation_id,
                "roomName": self._claims.room_name,
                "callerIdentity": caller_identity,
                "ruleId": rule_id,
                "destinationType": destination_type,
                "destination": destination,
                "dtmf": dtmf,
                "summary": summary,
            },
        )
        if data is None:
            code = "sip_rejected" if destination_type == "sip" else "twilio_rejected"
            return TransferStart(code=code)
        return TransferStart(
            code=str(data.get("code") or "twilio_rejected"),
            transfer_token=data.get("transferToken"),
            transfer_id=data.get("transferId"),
            call_sid=data.get("callSid"),
        )

    async def cancel(self, call_sid: str) -> None:
        await _post(
            self._claims,
            "transfer/cancel",
            {
                "conversationId": self._claims.conversation_id,
                "callSid": call_sid,
            },
        )
