"""Voice session event parity: engine label, handover expiry and re-ask.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_events.py -q
"""

from __future__ import annotations

from voice_agent.events import VoiceSessionEvents


def _events() -> tuple[VoiceSessionEvents, list[dict]]:
    published: list[dict] = []
    return VoiceSessionEvents("conversation-1", publish=published.append), published


def test_set_engine_updates_timing_engine_label():
    events, published = _events()
    assert events._engine == "pipeline"

    events.set_engine("realtime")
    events.realtime_response_timing(
        {},
        caller_stopped_at=None,
        caller_final_at=None,
        first_audio_at=None,
    )

    timing = [item for item in published if item["type"] == "timing"]
    assert timing
    assert timing[-1]["voice_turn_timing"]["engine"] == "realtime"


def test_handover_expired_and_reask_emit_stable_events():
    events, published = _events()
    from_identity = {"id": "flow-primary"}
    to_identity = {"id": "flow-manager"}

    events.handover_expired("request-1", from_identity, to_identity)
    events.handover_reask(
        "request-1",
        from_identity,
        to_identity,
        attempt=1,
        question="May I bring in the manager?",
    )

    kinds = [item["type"] for item in published]
    assert kinds == ["handover.expired", "handover.reask"]
    assert published[0]["requestId"] == "request-1"
    assert published[1]["attempt"] == 1
    assert published[1]["question"] == "May I bring in the manager?"


def test_realtime_turn_ids_are_monotonic_and_current_prefers_pipeline():
    events, _ = _events()
    events.set_engine("realtime")

    first = events.begin_realtime_turn(caller_stopped_at=1.0, caller_final_at=1.2)
    second = events.begin_realtime_turn(caller_stopped_at=2.0, caller_final_at=2.2)

    assert isinstance(first, int)
    assert second == first + 1
    assert events.current_turn_id() == second


def test_set_engine_clears_the_pending_realtime_turn():
    events, _ = _events()
    events.set_engine("realtime")
    turn_id = events.begin_realtime_turn(caller_final_at=1.0)
    assert events.current_turn_id() == turn_id

    events.set_engine("pipeline")

    assert events.current_turn_id() is None


def test_set_agent_rewrites_a_textless_realtime_turn():
    events, published = _events()
    events.set_engine("realtime")
    turn_id = events.begin_realtime_turn(caller_final_at=1.0)
    events.set_agent({"id": "flow-manager"})

    events.assistant_transcript("hello", turn_id=turn_id)

    finals = [item for item in published if item["type"] == "transcript.final"]
    assert finals[0]["agent"] == {"id": "flow-manager"}


def test_realtime_timing_carries_full_parity_keys():
    events, published = _events()
    events.set_engine("realtime")
    turn_id = events.begin_realtime_turn(caller_stopped_at=10.0, caller_final_at=10.5)

    timing = events.realtime_response_timing(
        {"ttft_ms": 120, "duration_ms": 900},
        caller_stopped_at=10.0,
        caller_final_at=10.5,
        first_audio_at=11.2,
        turn_id=turn_id,
        tts_streamed=True,
    )

    assert timing["engine"] == "realtime"
    assert timing["turn_kind"] == "caller"
    assert timing["turn_index"] == 1
    assert timing["tts_first_audio_ms"] is not None
    assert timing["endpointing_ms"] is not None
    assert timing["caller_to_speaking_ms"] is not None
    assert timing["t1_vad_end_ms"] == 0
    assert timing["t8_first_publish_ms"] is not None
    assert timing["tts_streamed"] is True

    emitted = [item for item in published if item["type"] == "timing"][0]
    assert emitted["turnId"] == turn_id
    assert emitted["firstDeltaMs"] is None
    assert emitted["interrupted"] is False
    assert emitted["durationMs"] == 900
