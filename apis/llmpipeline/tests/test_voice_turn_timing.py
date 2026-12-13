"""Turn timing: first-response latency and per-turn timing events."""

from __future__ import annotations

import asyncio
import time

from voice_agent.events import VoiceSessionEvents


def _turn_timings(published: list[dict]) -> list[dict]:
    return [
        event
        for event in published
        if event["type"] == "timing" and event["stage"] == "turn"
    ]


def test_a_streaming_final_before_vad_end_keeps_its_own_backdated_stop():
    persisted: list[dict] = []

    async def persist(_turn_id: int, timing: dict) -> None:
        persisted.append(timing)

    async def run() -> None:
        events = VoiceSessionEvents("c", publish=lambda _p: None, persist_turn=persist)
        for turn in (1, 2):
            events.user_state("speaking")
            await asyncio.sleep(0.2)
            spoken_until = time.perf_counter()
            await asyncio.sleep(0.1)
            events.caller_transcript(f"caller words {turn}")
            turn_id = events.begin_turn()
            await asyncio.sleep(0.15)
            events.user_state("listening", at=spoken_until)
            events.assistant_delta(turn_id, "Sure, I can help with that.")
            events.state("speaking")
            events.finish_turn(turn_id)
            await asyncio.sleep(0.05)
            events.tts_first_audio()
            events.state("listening")
        await events.aclose()

    asyncio.run(run())

    assert len(persisted) == 2
    for timing in persisted:
        assert 80 <= timing["endpointing_ms"] <= 250
        assert timing["caller_to_speaking_ms"] is not None
        assert timing["caller_to_speaking_ms"] >= timing["endpointing_ms"]
    assert [timing["turn_index"] for timing in persisted] == [1, 2]


def test_a_batch_turn_takes_the_backdated_stop_set_before_it_began():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)

    events.user_state("speaking")
    spoken_until = time.perf_counter()
    time.sleep(0.05)
    events.user_state("listening", at=spoken_until)
    events.stt_final(20)
    events.caller_transcript("yes")
    turn_id = events.begin_turn()
    events.finish_turn(turn_id, persist=False)

    [timing] = _turn_timings(published)
    assert timing["voice_turn_timing"]["endpointing_ms"] >= 50


def test_a_new_utterance_stop_never_lands_on_the_reply_to_the_last_one():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)

    events.caller_transcript("first")
    turn_id = events.begin_turn()
    events.user_state("speaking")
    events.user_state("listening")
    events.state("speaking")
    events.finish_turn(turn_id, persist=False)

    [timing] = _turn_timings(published)
    assert timing["voice_turn_timing"]["endpointing_ms"] is None


def test_a_discarded_preemptive_attempt_keeps_no_turn_number_or_interruption():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)

    events.user_state("speaking")
    spoken_until = time.perf_counter()
    events.caller_transcript("book a")
    attempt = events.begin_turn()
    events.assistant_delta(attempt, "Booking")
    events.user_state("listening", at=spoken_until)
    events.cancel_turn(attempt)

    real = events.begin_turn()
    events.state("speaking")
    events.tts_first_audio(real)
    events.finish_turn(real, persist=False)

    [timing] = _turn_timings(published)
    assert timing["interrupted"] is False
    assert timing["voice_turn_timing"]["turn_index"] == 1
    assert timing["voice_turn_timing"]["t1_vad_end_ms"] == 0
    assert timing["voice_turn_timing"]["caller_to_speaking_ms"] is not None
    assert timing["voice_turn_timing"]["endpointing_ms"] is not None


def test_a_new_turn_replacing_an_unspoken_attempt_is_not_an_interruption():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)

    events.caller_transcript("book a")
    events.begin_turn()
    events.caller_transcript("book a flight")
    real = events.begin_turn()
    events.state("speaking")
    events.finish_turn(real, persist=False)

    [timing] = _turn_timings(published)
    assert timing["interrupted"] is False
    assert timing["voice_turn_timing"]["turn_index"] == 1


def test_a_spoken_reply_cut_off_by_the_caller_still_counts_as_interrupted():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)

    events.caller_transcript("hello")
    first = events.begin_turn()
    events.state("speaking")
    events.cancel_turn(first)
    events.caller_transcript("wait")
    second = events.begin_turn()
    events.finish_turn(second, persist=False)

    timings = _turn_timings(published)
    assert [timing["interrupted"] for timing in timings] == [True, False]
    assert [timing["voice_turn_timing"]["turn_index"] for timing in timings] == [1, 2]


def test_the_turn_timing_reports_the_engine_stage_marks_the_stt_payload_and_the_tts_path():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)

    events.user_state("speaking")
    spoken_until = time.perf_counter()
    events.user_state("listening", at=spoken_until)
    events.stt_final(900, encode_ms=12, payload_kb=96, audio_ms=3000, sample_rate=16000)
    events.caller_transcript("hello")
    turn_id = events.begin_turn()
    started_at = time.perf_counter()
    events.record_llm_marks(
        turn_id,
        {"warm_up_done": started_at + 0.005, "model_first_chunk": started_at + 0.7},
    )
    events.assistant_delta(turn_id, "Hi.")
    events.tts_path(turn_id, streamed=True)
    events.state("speaking")
    events.tts_first_audio(turn_id)
    events.finish_turn(turn_id, persist=False)

    [timing] = _turn_timings(published)
    report = timing["voice_turn_timing"]
    assert report["stt_detail"] == {
        "encode_ms": 12,
        "payload_kb": 96,
        "audio_ms": 3000,
        "sample_rate": 16000,
    }
    assert set(report["llm_marks_ms"]) == {"warm_up_done", "model_first_chunk"}
    assert report["llm_marks_ms"]["model_first_chunk"] >= 690
    assert report["tts_streamed"] is True


def test_a_turn_without_stage_marks_adds_no_breakdown_keys():
    published: list[dict] = []
    events = VoiceSessionEvents("c", publish=published.append)

    events.caller_transcript("hello")
    turn_id = events.begin_turn()
    events.assistant_delta(turn_id, "Hi.")
    events.finish_turn(turn_id, persist=False)

    [timing] = _turn_timings(published)
    report = timing["voice_turn_timing"]
    assert "stt_detail" not in report
    assert "llm_marks_ms" not in report
    assert "tts_streamed" not in report
