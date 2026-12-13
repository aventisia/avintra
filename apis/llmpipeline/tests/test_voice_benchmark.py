"""Voice benchmark prompt loading and summary tests.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_voice_benchmark.py -q
"""

from __future__ import annotations

import wave

from livekit import rtc

from voice_agent.benchmark import (
    gate_failures,
    load_prompt,
    peak_level,
    summarize,
    summarize_turn_split,
)


def test_load_prompt_splits_a_wav_into_20ms_chunks(tmp_path):
    path = tmp_path / "hello.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x01\x00" * 1600)

    prompt = load_prompt(path)

    assert prompt.sample_rate == 16000
    assert prompt.channels == 1
    assert len(prompt.chunks) == 5
    assert all(len(chunk) == 640 for chunk in prompt.chunks)


def test_peak_level_reads_int16_frames():
    frame = rtc.AudioFrame.create(16000, 1, 160)
    frame.data[:] = memoryview(b"\x10\x00" * 80 + b"\xf0\xff" * 80).cast("h")

    assert peak_level(frame) == 16


def test_summary_reports_percentiles_and_skips_failed_turns():
    rows = [
        {"turn": 1, "first_audio_ms": 500},
        {"turn": 2, "first_audio_ms": 600},
        {"turn": 3, "first_audio_ms": 700},
        {"turn": 4, "first_audio_ms": None},
    ]

    assert "| 4 | 3 | 600 / 700 / 700 / 600 / 700 |" in summarize(rows)


def test_turn_split_reports_first_turn_apart_from_warm_turns():
    rows = [
        {"turn": 1, "first_audio_ms": 800},
        {"turn": 2, "first_audio_ms": 600},
        {"turn": 3, "first_audio_ms": 700},
    ]

    assert "| 800 / 800 / 800 / 800 / 800 | 600 / 700 / 700 / 650 / 700 |" in (
        summarize_turn_split(rows)
    )


def _rows(*values: int | None) -> list[dict]:
    return [
        {"turn": index, "first_audio_ms": value} for index, value in enumerate(values, 1)
    ]


def test_gate_passes_when_both_percentiles_are_within_budget():
    rows = _rows(*[800] * 9, 1000)

    assert gate_failures(rows, max_p50_ms=900, max_p95_ms=1100) == []


def test_gate_names_each_percentile_that_is_over_budget():
    rows = _rows(*[1000] * 9, 1500)

    assert gate_failures(rows, max_p50_ms=900, max_p95_ms=1100) == [
        "p50 1000 ms is over the 900 ms budget",
        "p95 1500 ms is over the 1100 ms budget",
    ]


def test_gate_only_checks_the_budgets_that_were_given():
    rows = _rows(*[1000] * 10)

    assert gate_failures(rows, max_p50_ms=None, max_p95_ms=1100) == []
    assert gate_failures(rows, max_p50_ms=900, max_p95_ms=None) == [
        "p50 1000 ms is over the 900 ms budget"
    ]


def test_gate_fails_instead_of_passing_vacuously_on_a_short_sample():
    assert gate_failures(_rows(*[500] * 9), max_p50_ms=900, max_p95_ms=900) == [
        "9 measured turns; the gate needs at least 10"
    ]


def test_gate_fails_when_a_turn_got_no_agent_audio():
    rows = _rows(*[500] * 10, None)

    assert gate_failures(rows, max_p50_ms=900, max_p95_ms=900) == [
        "1 of 11 turns got no agent audio"
    ]
