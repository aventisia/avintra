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
    ListEgressRequest,
    LiveKitAPI,
    RoomCompositeEgressRequest,
    StopEgressRequest,
)

from app.core.config import livekit_http_url, settings
from app.core.logger import logger

from .consent import ConsentGrant
from .consent.state import PURPOSE_AUDIO
from .metadata import VoiceJobClaims

QUALITY_RECORDING_ANNOUNCEMENT = "This call is being recorded for quality purposes."

# IMPORTANT NOTE: Azure container names are 3-63 lowercase letters, numbers, or
# hyphens, and must start and end with a letter or number.
_CONTAINER_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")


def container_name_is_valid(container_name: str) -> bool:
    return bool(_CONTAINER_NAME_PATTERN.fullmatch(container_name))


def recording_announcement(agent_settings: dict) -> str:
    """Return the notice spoken when the agent waives caller consent."""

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


def should_record(
    agent_settings: dict,
    claims: VoiceJobClaims,
    grant: ConsentGrant | None,
) -> bool:
    """Record only with an agent setting and a server-issued grant for this call."""

    return (
        bool(agent_settings.get("callRecording"))
        and grant is not None
        and grant.purpose == PURPOSE_AUDIO
        and grant.conversation_id == claims.conversation_id
    )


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


def _egress_started_at(egress) -> datetime:
    """Return the egress's own start time, so a reused one keeps its clock."""

    started_at = getattr(egress, "started_at", 0)
    return datetime.fromtimestamp(started_at / 1e9, UTC) if started_at else datetime.now(UTC)


async def start_recording(
    room_name: str,
    claims: VoiceJobClaims,
    agent_settings: dict,
    grant: ConsentGrant | None,
) -> VoiceRecording | None:
    """Start egress only from a server-issued grant; never fail the call."""

    if not should_record(agent_settings, claims, grant):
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
            active = await livekit.egress.list_egress(
                ListEgressRequest(room_name=room_name, active=True)
            )
            if active.items:
                # IMPORTANT NOTE: a retried job must reuse the egress the first
                # attempt started, or the room would produce a second file.
                egress = active.items[0]
                return VoiceRecording(
                    egress_id=str(egress.egress_id),
                    started_at=_egress_started_at(egress),
                )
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
