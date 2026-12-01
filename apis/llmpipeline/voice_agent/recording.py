"""Consent-gated call recording through the LiveKit egress service.

The worker records the mixed room audio to an audio-only OGG file in the
tenant's private Azure Blob container, under the ``recordings/`` prefix. The
blob path is derived from the conversation, so WorkspaceAPIs and the retention
job can find it without another table.

Recording requires the standard public Azure endpoint; custom endpoints disable
recording (LiveKit egress ``AzureBlobUpload`` carries only account/container —
verified against ``livekit-api 1.2.2``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from livekit.api import (
    AzureBlobUpload,
    EncodedFileOutput,
    EncodedFileType,
    LiveKitAPI,
    RoomCompositeEgressRequest,
    StopEgressRequest,
)

from app.core.config import livekit_http_url, settings
from app.core.logger import logger

from .metadata import VoiceJobClaims

RECORDING_ANNOUNCEMENT = "This call is being recorded."
QUALITY_RECORDING_ANNOUNCEMENT = "This call is being recorded for quality purposes."

# IMPORTANT NOTE: Azure container names are 3-63 lowercase letters, numbers, or
# hyphens, and must start and end with a letter or number.
_CONTAINER_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")


def container_name_is_valid(container_name: str) -> bool:
    return bool(_CONTAINER_NAME_PATTERN.fullmatch(container_name))


def recording_announcement(agent_settings: dict) -> str:
    """Return the notice spoken at the start of a recorded call."""

    if agent_settings.get("callRecordingConsentRequired", True):
        return RECORDING_ANNOUNCEMENT
    return QUALITY_RECORDING_ANNOUNCEMENT


@dataclass
class VoiceRecording:
    """One active egress recording, identified by its LiveKit egress id."""

    egress_id: str
    started_at: datetime

    async def stop(self) -> None:
        if not self.egress_id:
            return

        http_url = livekit_http_url()
        api_key = settings.LIVEKIT_API_KEY.strip()
        api_secret = settings.LIVEKIT_API_SECRET.strip()
        if not http_url or not api_key or not api_secret:
            return

        try:
            async with LiveKitAPI(
                url=http_url,
                api_key=api_key,
                api_secret=api_secret,
            ) as livekit:
                await livekit.egress.stop_egress(
                    StopEgressRequest(egress_id=self.egress_id)
                )
        except Exception:
            logger.exception(
                "[voice-agent] call recording failed to stop egress=%s",
                self.egress_id,
            )
            return

        logger.info("[voice-agent] call recording stopped egress=%s", self.egress_id)


def recording_blob_name(claims: VoiceJobClaims) -> str:
    """Return the tenant-container blob path the worker and WorkspaceAPIs share."""

    return f"recordings/{claims.conversation_id}.ogg"


def should_record(agent_settings: dict, claims: VoiceJobClaims) -> bool:
    """Record only when the agent enables it and the call is cleared to record."""

    return bool(agent_settings.get("callRecording")) and claims.recording_consent


def build_egress_request(
    room_name: str,
    claims: VoiceJobClaims,
) -> RoomCompositeEgressRequest | None:
    """Build the audio-only egress request, or ``None`` when storage is unset."""

    upload = azure_upload(claims.tenant_container)
    if upload is None:
        return None

    return RoomCompositeEgressRequest(
        room_name=room_name,
        audio_only=True,
        file=EncodedFileOutput(
            file_type=EncodedFileType.OGG,
            filepath=recording_blob_name(claims),
            azure=upload,
        ),
    )


def azure_upload(container_name: str) -> AzureBlobUpload | None:
    """Read the Azure destination from the WorkspaceAPIs connection string."""

    if not container_name_is_valid(container_name):
        return None

    connection = settings.AZURE_BLOB_STORAGE_CONNECTION_STRING.strip()
    if not connection:
        return None

    endpoint_suffix = _connection_value(connection, "EndpointSuffix").lower()
    if endpoint_suffix and endpoint_suffix != "core.windows.net":
        return None
    if _connection_value(connection, "BlobEndpoint"):
        return None

    account_name = _connection_value(connection, "AccountName")
    account_key = _connection_value(connection, "AccountKey")
    if not account_name or not account_key:
        return None

    return AzureBlobUpload(
        account_name=account_name,
        account_key=account_key,
        container_name=container_name,
    )


def _connection_value(connection: str, key: str) -> str:
    for part in connection.split(";"):
        name, separator, value = part.partition("=")
        if separator and name.strip().lower() == key.lower():
            return value.strip()
    return ""


async def start_recording(
    room_name: str,
    claims: VoiceJobClaims,
    agent_settings: dict,
) -> VoiceRecording | None:
    """Start egress when enabled and cleared to record; never fail the call."""

    if not should_record(agent_settings, claims):
        return None

    if not container_name_is_valid(claims.tenant_container):
        logger.warning(
            "[voice-agent] call recording is enabled but the tenant container is missing conversation=%s",
            claims.conversation_id,
        )
        return None

    request = build_egress_request(room_name, claims)
    if request is None:
        logger.warning(
            "[voice-agent] call recording is enabled but Azure storage is not configured conversation=%s",
            claims.conversation_id,
        )
        return None

    http_url = livekit_http_url()
    api_key = settings.LIVEKIT_API_KEY.strip()
    api_secret = settings.LIVEKIT_API_SECRET.strip()
    if not http_url or not api_key or not api_secret:
        logger.warning(
            "[voice-agent] call recording is enabled but LiveKit is not configured conversation=%s",
            claims.conversation_id,
        )
        return None

    try:
        async with LiveKitAPI(
            url=http_url,
            api_key=api_key,
            api_secret=api_secret,
        ) as livekit:
            info = await livekit.egress.start_room_composite_egress(request)
    except Exception:
        logger.exception(
            "[voice-agent] call recording failed to start conversation=%s",
            claims.conversation_id,
        )
        return None

    started_at = datetime.now(UTC)
    logger.info(
        "[voice-agent] call recording started conversation=%s egress=%s",
        claims.conversation_id,
        info.egress_id,
    )
    return VoiceRecording(egress_id=str(info.egress_id), started_at=started_at)
