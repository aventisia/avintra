"""Resolved VoiceAgent settings fetched from WorkspaceAPIs with the worker credential."""

from __future__ import annotations

import json
from dataclasses import replace

import httpx

from app.core.config import workspace_api_url
from app.core.http_clients import async_httpx_client
from app.core.logger import logger
from app.features.voice_sessions.schemas import MAX_VARIABLES_PAYLOAD_LENGTH

from .metadata import VoiceJobClaims, VoiceSessionRejected


def claims_with_tenant_container(
    claims: VoiceJobClaims, agent_settings: dict
) -> VoiceJobClaims:
    """Bind the tenant's recording container from the resolved settings to the job claims."""

    return replace(
        claims,
        tenant_container=str(agent_settings.get("tenantContainer") or ""),
    )


async def fetch_settings(claims: VoiceJobClaims) -> dict:
    """Fetch the S2 settings and fail closed unless they match the validated job."""

    headers = {
        "Authorization": f"Bearer {claims.worker_token}",
        "X-Env-Type": claims.env_type,
    }
    if claims.space_id:
        headers["X-Space-Id"] = claims.space_id
    if claims.variables:
        encoded_variables = json.dumps(claims.variables, separators=(",", ":"))
        if len(encoded_variables) > MAX_VARIABLES_PAYLOAD_LENGTH:
            raise VoiceSessionRejected("Voice session variables are too large.")
        headers["X-Voice-Variables"] = encoded_variables

    url = f"{workspace_api_url()}/assist/voice/settings/{claims.flow_version_id}"

    try:
        response = await async_httpx_client().get(
            url,
            headers=headers,
            params={"mode": claims.mode},
            timeout=15,
        )
    except httpx.HTTPError as error:
        logger.warning("[voice-agent] settings request failed: %s", type(error).__name__)
        raise VoiceSessionRejected("Voice agent settings are unreachable.") from error

    if not response.is_success:
        logger.warning("[voice-agent] settings rejected: status=%s", response.status_code)
        raise VoiceSessionRejected("Voice agent settings could not be resolved.")

    try:
        body = response.json()
    except ValueError as error:
        raise VoiceSessionRejected("Voice agent settings response is not JSON.") from error

    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        raise VoiceSessionRejected("Voice agent settings response is invalid.")

    if data.get("flowVersionId") != str(claims.flow_version_id):
        raise VoiceSessionRejected("Voice agent settings belong to another flow version.")
    if data.get("flowId") != str(claims.flow_id):
        raise VoiceSessionRejected("Voice agent settings belong to another flow.")
    if data.get("engineMode") not in {"pipeline", "realtime"}:
        raise VoiceSessionRejected("Voice agent engine mode is not supported.")

    return data


async def notify_transcript_webhook_ready(claims: VoiceJobClaims) -> None:
    """Best-effort signal that the flushed transcript is ready for one webhook delivery."""

    headers = {
        "Authorization": f"Bearer {claims.worker_token}",
        "X-Env-Type": claims.env_type,
    }
    if claims.space_id:
        headers["X-Space-Id"] = claims.space_id
    url = (
        f"{workspace_api_url()}/assist/voice/conversations/"
        f"{claims.conversation_id}/transcript-webhook"
    )
    try:
        response = await async_httpx_client().post(url, headers=headers, timeout=5)
        if not response.is_success:
            logger.warning(
                "[voice-agent] transcript webhook trigger rejected: status=%s conversation=%s",
                response.status_code,
                claims.conversation_id,
            )
    except Exception as error:
        logger.warning(
            "[voice-agent] transcript webhook trigger failed: %s conversation=%s",
            type(error).__name__,
            claims.conversation_id,
        )
