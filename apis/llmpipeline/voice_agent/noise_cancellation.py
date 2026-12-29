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
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from filelock import FileLock, Timeout
from voxlock.livekit import VoxLockFilter, preload

from app.core.logger import logger

from .caller_voice import CallerStream
from .metadata import VoiceJobClaims

STANDARD_MODE = "standard"
PHONE_SOURCES = frozenset({"PhoneInbound", "PhoneOutbound"})
MAX_CALLS_VARIABLE = "VOICE_NOISE_CANCELLATION_MAX_CALLS"
MODEL_LOAD_TIMEOUT_SECONDS = 5.0
STATUS_INTERVAL_SECONDS = 5.0
BEHIND_SHARE = 0.25
BEHIND_CHECKS = 2

STATUS_LEARNING = "learning"
STATUS_ON = "on"
STATUS_BEHIND = "behind"

SLOT_DIRECTORY = Path(tempfile.gettempdir()) / "avintra-voice-noise-cancellation"


class CallerFilter(VoxLockFilter):
    """VoxLock for one call, reporting whether the audio is really being filtered."""

    def __init__(self) -> None:
        super().__init__(threads=1)
        self._status = STATUS_LEARNING
        self._late_checks = 0
        self._counted = (0, 0, 0)

    def check_status(self) -> str:
        """Return the filter's status since the last check, which should be seconds ago."""

        caller = self._caller
        if caller is None or not caller.locked:
            self._status = STATUS_LEARNING
            return self._status

        segment, missed, sent = caller.seg, caller.missed, caller.out
        # IMPORTANT NOTE: VoxLock restarts its counters with every microphone segment.
        same_segment = segment == self._counted[0]
        new_missed = missed - (self._counted[1] if same_segment else 0)
        new_sent = sent - (self._counted[2] if same_segment else 0)
        self._counted = (segment, missed, sent)
        if new_sent <= 0:
            return self._status

        # IMPORTANT NOTE: VoxLock falls behind for a moment after each lock, so one late
        # check is normal and only repeated ones mean the host is too busy.
        self._late_checks = self._late_checks + 1 if new_missed / new_sent > BEHIND_SHARE else 0
        self._status = STATUS_BEHIND if self._late_checks >= BEHIND_CHECKS else STATUS_ON
        return self._status


@dataclass
class NoiseCancellation:
    """One call's filter and the host slot it holds until ``release``."""

    audio_filter: CallerFilter
    slot: FileLock
    watcher: asyncio.Task[None] | None = None

    def watch(self, on_status: Callable[[str], None], *, conversation_id: str) -> None:
        """Report each status change until ``release``."""

        self.watcher = asyncio.create_task(self._watch(on_status, conversation_id))

    def release(self) -> None:
        if self.watcher is not None:
            self.watcher.cancel()
        self.slot.release()

    async def _watch(self, on_status: Callable[[str], None], conversation_id: str) -> None:
        reported = STATUS_LEARNING
        while True:
            await asyncio.sleep(STATUS_INTERVAL_SECONDS)
            status = self.audio_filter.check_status()
            if status == reported:
                continue
            reported = status
            on_status(status)
            if status == STATUS_BEHIND:
                logger.warning(
                    "[voice-agent] noise cancellation is falling behind; audio is mostly "
                    "unfiltered conversation=%s",
                    conversation_id,
                )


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
            asyncio.to_thread(_load_model), timeout=MODEL_LOAD_TIMEOUT_SECONDS
        )
        return NoiseCancellation(CallerFilter(), slot)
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


def _load_model() -> None:
    # IMPORTANT NOTE: VoxLock's own live stream never changes voice. The filter asks the
    # process-wide model for its live stream, so replacing it here covers every call.
    model = preload(threads=1)
    model.live = partial(CallerStream, model)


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
