"""Post-call recording redaction and status sidecars.

Recordings are muted after the call ends. The raw file is never downloadable
until this pass writes a redacted status.
"""

from __future__ import annotations

import asyncio
import io
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.config import settings
from app.core.logger import logger
from app.features.redaction import RedactionPolicy

from .metadata import VoiceJobClaims
from .recording import (
    azure_upload,
    container_name_is_valid,
    recording_blob_name,
)

STATUS_NOT_REQUIRED = "not_required"
STATUS_PROCESSING = "processing"
STATUS_REDACTED = "redacted"
STATUS_FAILED = "failed"

RECORDING_BLOB_WAIT_DELAYS = (0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0)
DISCARD_BLOB_WAIT_DELAYS = (0.5, 1.0, 2.0, 3.0)

# IMPORTANT NOTE: the BlobServiceClient is thread-safe and kept for the process so
# finalization reuses one connection instead of opening one per blob operation.
_blob_service_client_cache = None


@dataclass(frozen=True)
class RecordingSegment:
    start_s: float
    end_s: float


def status_blob_name(claims: VoiceJobClaims) -> str:
    return f"recordings/{claims.conversation_id}.status.json"


def _blob_service_client(claims: VoiceJobClaims):
    global _blob_service_client_cache

    if not container_name_is_valid(claims.tenant_container):
        return None

    if _blob_service_client_cache is not None:
        return _blob_service_client_cache

    try:
        from azure.storage.blob import BlobServiceClient
    except Exception:
        return None

    connection = settings.AZURE_BLOB_STORAGE_CONNECTION_STRING.strip()
    if not connection:
        return None
    try:
        _blob_service_client_cache = BlobServiceClient.from_connection_string(connection)
    except Exception:
        logger.exception("[voice-agent] failed to create blob service client")
        return None
    return _blob_service_client_cache


def _upload_json(claims: VoiceJobClaims, blob_name: str, payload: dict) -> bool:
    client = _blob_service_client(claims)
    if client is None:
        return False
    try:
        blob = client.get_blob_client(container=claims.tenant_container, blob=blob_name)
        blob.upload_blob(
            json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            overwrite=True,
            content_type="application/json",
        )
        return True
    except Exception:
        logger.exception(
            "[voice-agent] failed to write recording status conversation=%s blob=%s",
            claims.conversation_id,
            blob_name,
        )
        return False


def write_recording_status(
    claims: VoiceJobClaims,
    status: str,
    *,
    reason: str | None = None,
    started_at: datetime | None = None,
) -> bool:
    payload = {
        "status": status,
        "updatedAt": datetime.now(UTC).isoformat(),
    }
    if started_at is not None:
        payload["startedAt"] = started_at.isoformat()
    if reason:
        payload["reason"] = reason
    return _upload_json(claims, status_blob_name(claims), payload)


def recording_redaction_policy(agent_settings: Mapping[str, Any] | None) -> RedactionPolicy:
    return RedactionPolicy.from_settings((agent_settings or {}).get("redaction"))


def recording_needs_redaction(agent_settings: Mapping[str, Any] | None) -> bool:
    return recording_redaction_policy(agent_settings).recording_required


def _download_blob(claims: VoiceJobClaims, blob_name: str) -> bytes | None:
    client = _blob_service_client(claims)
    if client is None:
        return None
    try:
        from azure.core.exceptions import ResourceNotFoundError
    except Exception:
        return None
    try:
        blob = client.get_blob_client(container=claims.tenant_container, blob=blob_name)
        return blob.download_blob().readall()
    except ResourceNotFoundError:
        # IMPORTANT NOTE: egress writes the file after stop_egress returns, so
        # the polling loop expects a missing blob until the upload lands.
        return None
    except Exception:
        logger.exception(
            "[voice-agent] failed to download recording conversation=%s",
            claims.conversation_id,
        )
        return None


def _upload_blob(claims: VoiceJobClaims, blob_name: str, data: bytes) -> bool:
    client = _blob_service_client(claims)
    if client is None:
        return False
    try:
        blob = client.get_blob_client(container=claims.tenant_container, blob=blob_name)
        blob.upload_blob(data, overwrite=True, content_type="audio/ogg")
        return True
    except Exception:
        logger.exception(
            "[voice-agent] failed to upload redacted recording conversation=%s",
            claims.conversation_id,
        )
        return False


def _delete_blob(claims: VoiceJobClaims, blob_name: str) -> bool:
    client = _blob_service_client(claims)
    if client is None:
        return False
    try:
        from azure.core.exceptions import ResourceNotFoundError
    except Exception:
        return False
    try:
        client.get_blob_client(container=claims.tenant_container, blob=blob_name).delete_blob()
        return True
    except ResourceNotFoundError:
        return False
    except Exception:
        # IMPORTANT NOTE: the consent gate already hides the recording, so a
        # storage error must not block teardown; it only leaves a non-downloadable
        # orphan for the retention job.
        logger.exception(
            "[voice-agent] failed to delete recording conversation=%s blob=%s",
            claims.conversation_id,
            blob_name,
        )
        return True


async def discard_recording(claims: VoiceJobClaims) -> None:
    """Delete the partial audio and its sidecar after a withdrawal."""

    # IMPORTANT NOTE: egress writes the file after stop_egress returns, so the
    # delete waits for the blob instead of racing the upload.
    for blob_name in (recording_blob_name(claims), status_blob_name(claims)):
        for delay_s in DISCARD_BLOB_WAIT_DELAYS:
            if await asyncio.to_thread(_delete_blob, claims, blob_name):
                break
            await asyncio.sleep(delay_s)


def _replacement_segment(duration_ms: int, audio, replacement: str):
    from pydub import AudioSegment
    from pydub.generators import Sine

    if replacement == "beep":
        tone = Sine(880).to_audio_segment(duration=duration_ms, volume=-24.0)
        tone = tone.set_frame_rate(audio.frame_rate).set_channels(audio.channels).set_sample_width(audio.sample_width)
        return tone
    silence = AudioSegment.silent(duration=duration_ms, frame_rate=audio.frame_rate)
    return silence.set_channels(audio.channels).set_sample_width(audio.sample_width)


def _mute_segments(
    audio_bytes: bytes,
    segments: list[RecordingSegment],
    *,
    replacement: str = "silence",
) -> bytes | None:
    try:
        from pydub import AudioSegment
    except Exception:
        logger.exception("[voice-agent] pydub unavailable for recording redaction")
        return None

    try:
        audio = AudioSegment.from_file(io.BytesIO(audio_bytes), format="ogg")
    except Exception:
        logger.exception("[voice-agent] failed to decode recording for redaction")
        return None

    try:
        merged = _merge_segments(segments, padding_ms=350, max_ms=len(audio))
        for segment in merged:
            start_ms = max(0, int(segment.start_s * 1000))
            end_ms = min(len(audio), int(segment.end_s * 1000))
            if end_ms <= start_ms:
                continue
            replacement_audio = _replacement_segment(end_ms - start_ms, audio, replacement)
            audio = audio[:start_ms] + replacement_audio + audio[end_ms:]
    except Exception:
        logger.exception("[voice-agent] failed to mute recording segments")
        return None

    output = io.BytesIO()
    try:
        audio.export(output, format="ogg", codec="libopus")
    except Exception:
        logger.exception("[voice-agent] failed to export redacted recording")
        return None
    return output.getvalue()


def _merge_segments(
    segments: list[RecordingSegment],
    *,
    padding_ms: int,
    max_ms: int,
) -> list[RecordingSegment]:
    if not segments:
        return []
    padded = []
    for segment in segments:
        start = max(0.0, segment.start_s - padding_ms / 1000)
        end = min(max_ms / 1000, segment.end_s + padding_ms / 1000)
        if end > start:
            padded.append(RecordingSegment(start, end))
    padded.sort(key=lambda item: item.start_s)
    merged = [padded[0]]
    for segment in padded[1:]:
        last = merged[-1]
        if segment.start_s <= last.end_s:
            merged[-1] = RecordingSegment(last.start_s, max(last.end_s, segment.end_s))
        else:
            merged.append(segment)
    return merged


async def _wait_for_blob(claims: VoiceJobClaims, blob_name: str) -> bytes | None:
    # IMPORTANT NOTE: egress finalization can lag stop_egress; the retry budget must
    # stay below RECORDING_FINALIZE_TIMEOUT_SECONDS or teardown cancels the status
    # write.
    for delay_s in RECORDING_BLOB_WAIT_DELAYS:
        data = await asyncio.to_thread(_download_blob, claims, blob_name)
        if data:
            return data
        await asyncio.sleep(delay_s)
    logger.warning(
        "[voice-agent] recording blob missing after retries conversation=%s blob=%s",
        claims.conversation_id,
        blob_name,
    )
    return None


async def finalize_recording(
    claims: VoiceJobClaims,
    agent_settings: dict,
    segments: list[RecordingSegment],
    *,
    had_recording: bool,
    started_at: datetime | None = None,
) -> None:
    """Apply post-call redaction and write the downloadable status sidecar."""

    if not had_recording:
        return

    policy = recording_redaction_policy(agent_settings)
    if not policy.recording_required:
        await asyncio.to_thread(
            write_recording_status,
            claims,
            STATUS_NOT_REQUIRED,
            reason="disabled",
            started_at=started_at,
        )
        return

    # IMPORTANT NOTE: patterns no longer detect PII, so a required recording
    # without an AI model must stay non-downloadable instead of shipping raw audio.
    if not policy.recording_active:
        await asyncio.to_thread(
            write_recording_status,
            claims,
            STATUS_FAILED,
            reason="redaction_unavailable",
            started_at=started_at,
        )
        return

    if not azure_upload(claims.tenant_container):
        await asyncio.to_thread(
            write_recording_status,
            claims,
            STATUS_FAILED,
            reason="storage_unavailable",
            started_at=started_at,
        )
        return

    await asyncio.to_thread(
        write_recording_status, claims, STATUS_PROCESSING, started_at=started_at
    )

    blob_name = recording_blob_name(claims)
    data = await _wait_for_blob(claims, blob_name)
    if not data:
        await asyncio.to_thread(
            write_recording_status,
            claims,
            STATUS_FAILED,
            reason="recording_missing",
            started_at=started_at,
        )
        return

    # IMPORTANT NOTE: the batcher marks detection failure with a negative segment;
    # an empty list means it ran and found nothing, so only the sentinel fails closed.
    if any(segment.start_s < 0 for segment in segments):
        await asyncio.to_thread(
            write_recording_status,
            claims,
            STATUS_FAILED,
            reason="alignment_unavailable",
            started_at=started_at,
        )
        return

    redacted = data
    if segments:
        redacted = await asyncio.to_thread(
            _mute_segments,
            data,
            segments,
            replacement=policy.recording_replacement,
        )
        if redacted is None:
            await asyncio.to_thread(
                write_recording_status,
                claims,
                STATUS_FAILED,
                reason="mute_failed",
                started_at=started_at,
            )
            return

    uploaded = await asyncio.to_thread(_upload_blob, claims, blob_name, redacted)
    if not uploaded:
        await asyncio.to_thread(
            write_recording_status,
            claims,
            STATUS_FAILED,
            reason="upload_failed",
            started_at=started_at,
        )
        return

    await asyncio.to_thread(
        write_recording_status,
        claims,
        STATUS_REDACTED if segments else STATUS_NOT_REQUIRED,
        reason="no_pii_detected" if not segments else None,
        started_at=started_at,
    )
