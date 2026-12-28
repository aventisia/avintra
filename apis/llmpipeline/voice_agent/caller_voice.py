"""Keep VoxLock on the caller when another voice was heard first.

VoxLock isolates the first voice that stands out and never changes it. A video
playing before the caller speaks would win that lock, and the caller would be the
one removed. The caller sits nearest the microphone, so a clearly louder voice
that holds for about three seconds takes the lock over.
"""

from __future__ import annotations

import math

import numpy as np
from voxlock.core import SAMPLE, SR, LiveStream, VoxLock, loud_sample

from app.core.logger import logger

HISTORY_SECONDS = 10
WARM_UP_SECONDS = 3
CHECK_SAMPLES = SR // 2
LOUDER_BY_DB = 4.0
SETTLED_WITHIN_DB = 0.5
FRAME_SAMPLES = 160
PEAK_SHARE = 0.1


class CallerStream:
    """A VoxLock live stream that moves its lock to a clearly louder voice."""

    def __init__(self, model: VoxLock, sec: float = 3.0) -> None:
        self._model = model
        self._stream = LiveStream(model, sec)
        self._locked_level: float | None = None
        self._last_level = -math.inf
        self._history = np.zeros(0, np.float32)
        self._received = 0
        self._returned = 0
        self._to_skip = 0
        self._unchecked = 0

    @property
    def locked(self) -> bool:
        return self._locked_level is not None

    def push(self, chunk: np.ndarray) -> np.ndarray:
        chunk = np.asarray(chunk, np.float32)
        self._received += len(chunk)
        self._history = np.concatenate([self._history, chunk])[-HISTORY_SECONDS * SR :]
        output = self._continue(self._stream.push(chunk))

        self._unchecked += len(chunk)
        if self._unchecked < CHECK_SAMPLES:
            return output
        self._unchecked = 0
        if not self._louder_voice_settled():
            return output
        return np.concatenate([output, self._lock_to_loudest()])

    def _louder_voice_settled(self) -> bool:
        if len(self._history) < SAMPLE:
            return False
        level = speech_level(self._loudest())
        previous, self._last_level = self._last_level, level
        if self._locked_level is None:
            if getattr(self._stream, "locked", True):
                self._locked_level = level
            return False
        # IMPORTANT NOTE: while the louder voice is still filling the window, the sample
        # would hold both voices, so the switch waits until the level stops rising.
        return (
            level > self._locked_level + LOUDER_BY_DB
            and level <= previous + SETTLED_WITHIN_DB
        )

    def _lock_to_loudest(self) -> np.ndarray:
        sample = self._loudest()
        self._locked_level = speech_level(sample)
        self._stream = self._model.stream(sample)
        # IMPORTANT NOTE: a stream started mid-speech can mute its own voice for the rest
        # of the call, so it first hears the recent audio and that output is dropped. Live
        # audio goes out unfiltered while it does, so the warm-up stays short.
        warm_up = self._history[-WARM_UP_SECONDS * SR :]
        self._to_skip = self._returned - (self._received - len(warm_up))
        logger.info("[voice-agent] noise cancellation moved to a louder voice")
        return self._continue(self._stream.push(warm_up))

    def _loudest(self) -> np.ndarray:
        return loud_sample(self._history, within=HISTORY_SECONDS)

    def _continue(self, output: np.ndarray) -> np.ndarray:
        skipped = min(self._to_skip, len(output))
        self._to_skip -= skipped
        output = output[skipped:]
        self._returned += len(output)
        return output


def speech_level(sample: np.ndarray) -> float:
    """The sample's level in dB without its loudest frames, so a slammed door is not a voice."""

    frames = sample[: len(sample) // FRAME_SAMPLES * FRAME_SAMPLES].reshape(-1, FRAME_SAMPLES)
    energy = np.sort((frames**2).mean(axis=1))
    kept = energy[: len(energy) - int(len(energy) * PEAK_SHARE)]
    return 10 * math.log10(float(kept.mean()) + 1e-10)
