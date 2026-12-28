"""Which voice `standard` noise cancellation keeps, with a stand-in for the VoxLock model.

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_voice_caller_voice.py -q
"""

from __future__ import annotations

import numpy as np
import pytest
from voxlock.core import SR

from voice_agent.caller_voice import CallerStream, speech_level

TAIL = 128


class _Stream:
    """Returns what it hears, a fixed tail behind, like a VoxLock stream."""

    locked = True

    def __init__(self):
        self._held = np.zeros(0, np.float32)

    def push(self, chunk):
        heard = np.concatenate([self._held, chunk])
        ready = max(0, len(heard) - TAIL)
        self._held = heard[ready:]
        return heard[:ready]


class _Model:
    def __init__(self):
        self.samples: list[np.ndarray] = []

    def stream(self, sample):
        self.samples.append(sample)
        return _Stream()


def _voice(seconds: float, level_db: float) -> np.ndarray:
    noise = np.random.default_rng(0).normal(0, 1, int(seconds * SR)).astype(np.float32)
    return noise * 10 ** (level_db / 20)


@pytest.fixture
def stream():
    caller_stream = CallerStream(_Model())
    caller_stream._stream = _Stream()
    return caller_stream


def _play(stream, audio):
    step = SR // 20
    return np.concatenate([stream.push(audio[i : i + step]) for i in range(0, len(audio), step)])


def test_the_lock_moves_once_to_a_clearly_louder_voice(stream):
    _play(stream, np.concatenate([_voice(6, -40), _voice(8, -30)]))

    [sample] = stream._model.samples
    assert speech_level(sample) == pytest.approx(-30, abs=0.5), "the sample holds only the caller"


@pytest.mark.parametrize("level", [-50, -40, -37])
def test_quieter_and_similar_voices_leave_the_lock_alone(stream, level):
    _play(stream, np.concatenate([_voice(6, -40), _voice(12, level)]))

    assert stream._model.samples == []


def test_a_slammed_door_does_not_take_the_lock(stream):
    audio = _voice(12, -40)
    audio[6 * SR : 6 * SR + SR // 5] = _voice(0.2, -5)
    _play(stream, audio)

    assert stream._model.samples == []


def test_the_audio_continues_without_a_gap_or_repeat_across_a_switch(stream):
    audio = np.concatenate([_voice(6, -40), _voice(8, -30)])
    output = _play(stream, audio)

    assert stream._model.samples
    np.testing.assert_array_equal(output, audio[: len(output)])
    assert len(audio) - len(output) == TAIL
