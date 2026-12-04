"""Consent-gated in-worker call recording.

The worker records the caller and agent audio to an OGG/Opus file and uploads it
to the tenant's private Azure Blob container, under the ``recordings/`` prefix.
The blob path is derived from the conversation, so WorkspaceAPIs and the
retention job can find it without another table.

The capture is the LiveKit Agents SDK's in-process ``RecorderIO``; no separate
Egress service, container, or Redis is involved.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.config import settings
from app.core.logger import logger

from .consent import ConsentGrant
from .consent.state import PURPOSE_AUDIO
from .metadata import VoiceJobClaims

if TYPE_CHECKING:
    from livekit.agents import AgentSession

QUALITY_RECORDING_ANNOUNCEMENT = "This call is being recorded for quality purposes."

# IMPORTANT NOTE: Azure container names are 3-63 lowercase letters, numbers, or
# hyphens, and must start and end with a letter or number.
_CONTAINER_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")


def container_name_is_valid(container_name: str) -> bool:
    return bool(_CONTAINER_NAME_PATTERN.fullmatch(container_name))


def recording_announcement(agent_settings: dict) -> str:
    """Return the notice spoken when the agent waives caller consent."""

    return QUALITY_RECORDING_ANNOUNCEMENT


def recording_storage_configured(container_name: str) -> bool:
    """Whether the tenant container and the Azure connection string are usable."""

    return container_name_is_valid(container_name) and bool(
        settings.AZURE_BLOB_STORAGE_CONNECTION_STRING.strip()
    )


def recording_filename(claims: VoiceJobClaims) -> str:
    """Return the local file name of the call's recording."""

    return f"{claims.conversation_id}.ogg"


def recording_blob_name(claims: VoiceJobClaims) -> str:
    """Return the tenant-container blob path the worker and WorkspaceAPIs share."""

    return f"recordings/{recording_filename(claims)}"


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


class RecordingManager:
    """One in-worker recording of the agent session's caller and agent audio."""

    def __init__(self, session: AgentSession, path: Path) -> None:
        self._session = session
        self._path = path
        self._recorder = None
        self._started_at = datetime.now(UTC)

    @property
    def path(self) -> Path:
        return self._path

    @property
    def started_at(self) -> datetime:
        return self._started_at

    async def start(self) -> None:
        if self._recorder is not None:
            return
        if self._session.input.audio is None or self._session.output.audio is None:
            raise RuntimeError("agent session audio is not ready")

        # IMPORTANT NOTE: RecorderIO is the SDK's own internal recorder, not a
        # public module; livekit-agents is pinned and a test guards the contract.
        from livekit.agents.voice.recorder_io import RecorderIO

        recorder = RecorderIO(
            agent_session=self._session,
            sample_rate=48_000,
            constant_bit_rate=True,
        )
        self._recorder = recorder
        self._session.input.audio = recorder.record_input(self._session.input.audio)
        self._session.output.audio = recorder.record_output(self._session.output.audio)
        await recorder.start(output_path=self._path)
        # IMPORTANT NOTE: the sidecar and the player use wall-clock time; redaction
        # offsets use perf_counter, so the two clocks are never mixed.
        self._started_at = datetime.fromtimestamp(
            recorder.recording_started_at or time.time(), UTC
        )

    async def stop(self) -> None:
        if self._recorder is not None:
            # IMPORTANT NOTE: the SDK's tap keeps forwarding frames after aclose,
            # so the call's audio continues to flow without the recorder.
            await self._recorder.aclose()
            self._recorder = None

    async def discard(self) -> None:
        try:
            await self.stop()
        except Exception:
            logger.exception("[voice-agent] call recording discard failed")
        try:
            self._path.unlink(missing_ok=True)
        except OSError:
            logger.exception("[voice-agent] call recording file could not be deleted")


async def start_recording(
    agent_session: AgentSession | None,
    path: Path,
    claims: VoiceJobClaims,
    agent_settings: dict,
    grant: ConsentGrant | None,
) -> RecordingManager | None:
    """Start the in-worker recorder only from a server-issued grant; never fail the call."""

    if not should_record(agent_settings, claims, grant):
        return None

    if agent_session is None:
        logger.warning(
            "[voice-agent] call recording is enabled but the agent session is not ready conversation=%s",
            claims.conversation_id,
        )
        return None

    if not recording_storage_configured(claims.tenant_container):
        logger.warning(
            "[voice-agent] call recording is enabled but Azure storage is not configured conversation=%s",
            claims.conversation_id,
        )
        return None

    manager = RecordingManager(agent_session, path)
    try:
        await manager.start()
    except Exception:
        logger.exception(
            "[voice-agent] call recording failed to start conversation=%s",
            claims.conversation_id,
        )
        await manager.discard()
        return None

    logger.info(
        "[voice-agent] call recording started conversation=%s",
        claims.conversation_id,
    )
    return manager
