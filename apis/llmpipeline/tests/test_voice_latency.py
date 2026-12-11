"""Turn-timing benchmark aggregation tests for #373 (Phase 5, slice 6).

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_voice_latency.py -q
"""

from __future__ import annotations

import asyncio

import pytest

from voice_agent.latency import (
    end_to_end_values,
    load_timings,
    over_target,
    parse_configs,
    percentile,
    stage_values,
    summarize,
    summarize_turn_split,
    target_for,
    verdicts,
)

PIPELINE_TIMING = {
    "stt_ms": 300,
    "llm_first_token_ms": 500,
    "tts_first_audio_ms": 800,
    "turn_total_ms": 1200,
    "endpointing_ms": 250,
    "caller_to_speaking_ms": 1350,
    "reference": "speech_end",
    "ttft_ms": None,
    "duration_ms": None,
}

REALTIME_TIMING = {
    "stt_ms": None,
    "llm_first_token_ms": None,
    "tts_first_audio_ms": None,
    "turn_total_ms": None,
    "endpointing_ms": None,
    "caller_to_speaking_ms": None,
    "ttft_ms": 420,
    "duration_ms": 2100,
}


def test_percentile_uses_nearest_rank() -> None:
    values = list(range(1, 11))

    assert percentile(values, 50) == 5
    assert percentile(values, 95) == 10
    assert percentile([7], 95) == 7


def test_pipeline_stages_report_speech_end_relative_values() -> None:
    assert stage_values(PIPELINE_TIMING) == {
        "stt": 300,
        "endpointing": 250,
        "first_token": 500,
        "first_audio": 800,
        "end_to_end": 1350,
    }


def test_realtime_falls_back_to_ttft_for_first_token_only() -> None:
    assert stage_values(REALTIME_TIMING) == {
        "stt": None,
        "endpointing": None,
        "first_token": 420,
        "first_audio": None,
        "end_to_end": None,
    }


def test_a_transcript_referenced_turn_is_not_reported_as_caller_latency() -> None:
    timing = dict(
        REALTIME_TIMING,
        reference="transcript",
        transcript_to_speaking_ms=2600,
        tts_first_audio_ms=None,
        caller_to_speaking_ms=None,
    )

    assert stage_values(timing)["end_to_end"] is None


def test_a_turn_without_an_acoustic_reference_is_not_reported() -> None:
    timing = dict(REALTIME_TIMING, caller_to_speaking_ms=880)

    assert stage_values(timing)["end_to_end"] is None


def test_a_speech_end_referenced_realtime_turn_is_reported() -> None:
    timing = dict(
        REALTIME_TIMING,
        reference="speech_end",
        caller_to_speaking_ms=880,
        tts_first_audio_ms=880,
    )

    assert stage_values(timing)["end_to_end"] == 880
    assert stage_values(timing)["first_audio"] == 880


def test_summarize_renders_p50_p95_and_skips_missing_stages() -> None:
    table = summarize(
        {
            "batch": [PIPELINE_TIMING, dict(PIPELINE_TIMING, stt_ms=100)],
            "realtime": [REALTIME_TIMING],
        }
    )
    rows = table.splitlines()

    assert rows[0].startswith("| Configuration | Turns | Measured | STT p50 / p95 (ms)")
    assert "| batch | 2 | 2 | 100 / 300 | 250 / 250 | 500 / 500 | 800 / 800 | 1350 / 1350 |" in rows
    assert "| realtime | 1 | 0 | - | - | 420 / 420 | - | - |" in rows


def test_parse_configs_reads_one_conversation_list_per_engine() -> None:
    configs = parse_configs(["batch=a,b", "realtime=c"])

    assert configs == {"batch": ["a", "b"], "realtime": ["c"]}


def test_verdicts_require_ten_measured_turns_and_compare_p95_to_the_target() -> None:
    meeting = [dict(PIPELINE_TIMING, caller_to_speaking_ms=700)] * 10
    missing = [dict(PIPELINE_TIMING, caller_to_speaking_ms=1200)] * 10
    short = [dict(PIPELINE_TIMING, caller_to_speaking_ms=700)] * 9

    assert verdicts({"batch": meeting}) == [
        "batch: p95 end-to-end 700 ms meets the 1100 ms target."
    ]
    assert verdicts({"batch": missing}) == [
        "batch: p95 end-to-end 1200 ms exceeds the 1100 ms target."
    ]
    assert verdicts({"batch": short}) == [
        "batch: 9 turns with an end-to-end measurement;"
        " record at least 10 before quoting."
    ]
    assert verdicts({"batch": short[:1]}) == [
        "batch: 1 turn with an end-to-end measurement;"
        " record at least 10 before quoting."
    ]


def test_over_target_names_the_configurations_whose_p95_exceeds_their_target() -> None:
    meeting = [dict(PIPELINE_TIMING, caller_to_speaking_ms=1100)] * 10
    missing = [dict(PIPELINE_TIMING, caller_to_speaking_ms=1101)] * 10
    realtime_over = [dict(PIPELINE_TIMING, caller_to_speaking_ms=951, turn_kind="caller")] * 10

    assert over_target({"batch": meeting}) == []
    assert over_target({"batch": missing, "streaming": meeting}) == ["batch"]
    assert over_target({"realtime": realtime_over}) == ["realtime"]
    assert over_target({"batch": []}) == []


def test_realtime_uses_the_tighter_first_audio_gate() -> None:
    at_target = [dict(PIPELINE_TIMING, caller_to_speaking_ms=950, turn_kind="caller")] * 10
    over = [dict(PIPELINE_TIMING, caller_to_speaking_ms=951, turn_kind="caller")] * 10

    assert verdicts({"realtime": at_target}) == [
        "realtime: p95 end-to-end 950 ms meets the 950 ms target."
    ]
    assert verdicts({"realtime": over}) == [
        "realtime: p95 end-to-end 951 ms exceeds the 950 ms target."
    ]


def test_intro_turns_never_count_as_caller_latency() -> None:
    caller = [dict(PIPELINE_TIMING, caller_to_speaking_ms=700, turn_kind="caller")] * 10
    intro = [dict(PIPELINE_TIMING, caller_to_speaking_ms=2500, turn_kind="intro")] * 2

    assert end_to_end_values([*intro, *caller]) == [700] * 10
    assert verdicts({"batch": [*intro, *caller]}) == [
        "batch: p95 end-to-end 700 ms meets the 1100 ms target."
    ]
    assert "| batch | 10 | 10 |" in summarize({"batch": [*intro, *caller]})


def test_turn_split_reports_turn_one_apart_from_warm_turns() -> None:
    first = [dict(PIPELINE_TIMING, caller_to_speaking_ms=900, turn_index=1)] * 2
    warm = [dict(PIPELINE_TIMING, caller_to_speaking_ms=600, turn_index=2)] * 3

    table = summarize_turn_split({"batch": [*first, *warm]})
    rows = table.splitlines()

    assert "| batch | 900 / 900 | 600 / 600 |" in rows


def test_realtime_variant_names_use_the_tighter_gate() -> None:
    assert target_for("realtime-openai") == 950
    assert target_for("pipeline") == 1100


def test_turns_without_a_turn_index_count_as_warm() -> None:
    warm = [dict(PIPELINE_TIMING, caller_to_speaking_ms=600)] * 2

    table = summarize_turn_split({"batch": warm})

    assert "| batch | - | 600 / 600 |" in table.splitlines()


def test_turns_column_counts_only_measured_caller_turns() -> None:
    rows = [dict(PIPELINE_TIMING, caller_to_speaking_ms=700)] * 2
    rows.append(dict(PIPELINE_TIMING, caller_to_speaking_ms=None))

    assert "| batch | 3 | 2 |" in summarize({"batch": rows})


def test_verdicts_do_not_count_turns_without_an_end_to_end_reference() -> None:
    timings = [dict(PIPELINE_TIMING, caller_to_speaking_ms=700)] * 10
    timings.append(dict(PIPELINE_TIMING, caller_to_speaking_ms=None))
    timings.append(REALTIME_TIMING)

    assert end_to_end_values(timings) == [700] * 10
    assert verdicts({"batch": timings}) == [
        "batch: p95 end-to-end 700 ms meets the 1100 ms target."
    ]


def test_load_timings_rejects_a_non_uuid_before_querying() -> None:
    with pytest.raises(SystemExit, match="conversation UUID"):
        asyncio.run(load_timings(["not-a-uuid"]))
