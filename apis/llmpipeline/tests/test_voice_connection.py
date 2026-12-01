"""Connection-time benchmark aggregation and release-gate tests for #620.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_voice_connection.py -q
"""

from __future__ import annotations

from voice_agent.connection import (
    MIN_CONNECTION_SAMPLES,
    ConnectionSample,
    has_full_sample,
    summarize,
    verdicts,
)


def _sample(total_ms: int | None, **overrides: int) -> ConnectionSample:
    return ConnectionSample(
        create_ms=overrides.get("create_ms", 60),
        dispatch_wait_ms=overrides.get("dispatch_wait_ms", 210),
        worker_connect_ms=overrides.get("worker_connect_ms", 350),
        caller_join_ms=overrides.get("caller_join_ms", 380),
        agent_start_ms=overrides.get("agent_start_ms", 15),
        total_ms=total_ms,
    )


def test_summarize_renders_p50_p95_and_skips_missing_stages() -> None:
    rows = summarize(
        [
            _sample(700),
            _sample(900, create_ms=120),
            _sample(None),
        ]
    ).splitlines()

    assert rows[0].startswith("| Runs | Session creation p50 / p95 (ms)")
    assert "| 3 | 60 / 120 | 210 / 210 | 350 / 350 | 380 / 380 | 15 / 15 | 700 / 900 |" in rows


def test_verdicts_require_five_measured_calls() -> None:
    short = [_sample(700) for _ in range(MIN_CONNECTION_SAMPLES - 1)]

    assert has_full_sample(short) is False
    assert verdicts(short) == [
        f"{len(short)} sessions measured; record at least "
        f"{MIN_CONNECTION_SAMPLES} before quoting."
    ]


def test_verdicts_use_the_configured_target() -> None:
    samples = [_sample(700)] * MIN_CONNECTION_SAMPLES

    assert has_full_sample(samples) is True
    assert verdicts(samples) == [
        "p95 total 700 ms meets the 5000 ms target (max 700 ms)."
    ]
    assert verdicts(samples, target_ms=600) == [
        "p95 total 700 ms exceeds the 600 ms target (max 700 ms)."
    ]


def test_verdicts_fail_past_the_target_after_five_samples() -> None:
    slow = [_sample(1200)] * 4 + [_sample(6200)]

    assert verdicts(slow) == [
        "p95 total 6200 ms exceeds the 5000 ms target (max 6200 ms)."
    ]


def test_verdicts_ignore_calls_that_never_became_ready() -> None:
    samples = [_sample(700)] * MIN_CONNECTION_SAMPLES
    samples.append(_sample(None))

    assert has_full_sample(samples) is True
    assert verdicts(samples) == [
        "p95 total 700 ms meets the 5000 ms target (max 700 ms)."
    ]
