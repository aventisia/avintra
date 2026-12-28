"""Server-side caller isolation for the ``standard`` noise-cancellation mode.

VoxLock runs inside the voice worker and keeps only the caller's voice before
turn detection and speech-to-text. It costs over half a CPU core per call, so
each host runs a limited number of filtered calls; a call past the limit, or one
whose model cannot load, continues with unfiltered audio.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock, Timeout
from voxlock.livekit import VoxLockFilter, preload

from app.core.logger import logger

from .metadata import VoiceJobClaims

STANDARD_MODE = "standard"
PHONE_SOURCES = frozenset({"PhoneInbound", "PhoneOutbound"})
MAX_CALLS_VARIABLE = "VOICE_NOISE_CANCELLATION_MAX_CALLS"
MODEL_LOAD_TIMEOUT_SECONDS = 5.0
SLOT_DIRECTORY = Path(tempfile.gettempdir()) / "avintra-voice-noise-cancellation"


@dataclass
class NoiseCancellation:
    """One call's filter and the host slot it holds until ``release``."""

    audio_filter: VoxLockFilter
    slot: FileLock

    def release(self) -> None:
        self.slot.release()


def standard_requested(claims: VoiceJobClaims, agent_settings: dict) -> bool:
    # IMPORTANT NOTE: VoxLock raises the word error rate on ordinary phone audio, so
    # phone calls stay unfiltered until the telephony mode has its own provider.
    return (
        agent_settings.get("noiseCancellation") == STANDARD_MODE
        and claims.voice_source not in PHONE_SOURCES
    )


async def start_noise_cancellation(claims: VoiceJobClaims) -> NoiseCancellation | None:
    """Reserve a host slot and load the model, or return None to run the call unfiltered."""

    slot = _acquire_slot()
    if slot is None:
        logger.warning(
            "[voice-agent] noise cancellation is at its host limit; audio is unfiltered "
            "conversation=%s",
            claims.conversation_id,
        )
        return None

    try:
        await asyncio.wait_for(
            asyncio.to_thread(preload, threads=1), timeout=MODEL_LOAD_TIMEOUT_SECONDS
        )
        return NoiseCancellation(VoxLockFilter(threads=1), slot)
    except asyncio.CancelledError:
        slot.release()
        raise
    except Exception:
        slot.release()
        logger.exception(
            "[voice-agent] noise cancellation could not start; audio is unfiltered "
            "conversation=%s",
            claims.conversation_id,
        )
        return None


def max_filtered_calls() -> int:
    default = max(1, (os.cpu_count() or 1) // 2)
    raw = (os.getenv(MAX_CALLS_VARIABLE) or "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        logger.warning(
            "[voice-agent] ignoring invalid %s=%r; using %d", MAX_CALLS_VARIABLE, raw, default
        )
        return default


def _acquire_slot() -> FileLock | None:
    # IMPORTANT NOTE: each call runs in its own job process, so the limit needs a lock
    # they all see. The OS drops a file lock with its process, so a crashed call
    # cannot leak its slot.
    try:
        SLOT_DIRECTORY.mkdir(parents=True, exist_ok=True)
        for index in range(max_filtered_calls()):
            slot = FileLock(SLOT_DIRECTORY / f"{index}.lock")
            try:
                slot.acquire(timeout=0)
                return slot
            except Timeout:
                continue
    except OSError:
        logger.warning("[voice-agent] noise cancellation slots are unavailable", exc_info=True)
    return None
