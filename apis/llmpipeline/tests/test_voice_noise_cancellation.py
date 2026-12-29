"""`standard` noise cancellation: who gets the filter, the host limit, and the fallback.

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_voice_noise_cancellation.py -q
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest

from voice_agent import noise_cancellation, session_runtime
from voice_agent.events import VoiceSessionEvents

from .voice_test_helpers import voice_claims


@pytest.fixture(autouse=True)
def _host(monkeypatch, tmp_path):
    monkeypatch.setattr(noise_cancellation, "SLOT_DIRECTORY", tmp_path / "slots")
    monkeypatch.setattr(noise_cancellation, "preload", lambda **_: SimpleNamespace())
    monkeypatch.setenv(noise_cancellation.MAX_CALLS_VARIABLE, "1")


def _session(mode: str = "standard", source: str = "Studio", published: list | None = None):
    return session_runtime.VoiceSession(
        ctx=SimpleNamespace(room=SimpleNamespace(name="voice-room")),
        claims=replace(voice_claims(), voice_source=source),
        agent_settings={"noiseCancellation": mode},
        started_at=0.0,
        events=VoiceSessionEvents("conversation-1", publish=(published or []).append),
        lifecycle=None,
        caller_identity="caller",
    )


def _filter_of(session):
    options = asyncio.run(session_runtime._room_options(session))
    return options.get_audio_input_options().noise_cancellation


@pytest.mark.parametrize("source", ["Studio", "Widget"])
def test_standard_filters_browser_calls(source):
    session = _session(source=source)

    assert _filter_of(session) is session.noise_cancellation.audio_filter


@pytest.mark.parametrize(
    ("mode", "source"),
    [
        ("none", "Studio"),
        ("auto", "Studio"),
        ("standard", "PhoneInbound"),
        ("standard", "PhoneOutbound"),
    ],
)
def test_other_modes_and_phone_calls_stay_unfiltered(mode, source):
    session = _session(mode, source)

    assert _filter_of(session) is None
    assert session.noise_cancellation is None


def test_a_call_past_the_host_limit_runs_unfiltered_until_a_slot_frees():
    first, second, third = _session(), _session(), _session()

    assert _filter_of(first) is not None
    assert _filter_of(second) is None

    first.noise_cancellation.release()
    assert _filter_of(third) is not None


def test_the_limit_is_shared_with_other_processes_and_survives_their_crash(tmp_path):
    slots = tmp_path / "slots"
    slots.mkdir()
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys, time; from filelock import FileLock; "
            "lock = FileLock(sys.argv[1]); lock.acquire(); print('held', flush=True); time.sleep(60)",
            str(slots / "0.lock"),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        assert _filter_of(_session()) is None
    finally:
        holder.kill()
        holder.wait()

    assert _filter_of(_session()) is not None


def test_zero_turns_the_filter_off(monkeypatch):
    monkeypatch.setenv(noise_cancellation.MAX_CALLS_VARIABLE, "0")

    assert _filter_of(_session()) is None


@pytest.mark.parametrize(("cpus", "expected"), [(1, 1), (2, 1), (8, 4)])
def test_the_default_limit_leaves_half_the_host(monkeypatch, cpus, expected):
    monkeypatch.delenv(noise_cancellation.MAX_CALLS_VARIABLE)
    monkeypatch.setattr(noise_cancellation.os, "cpu_count", lambda: cpus)

    assert noise_cancellation.max_filtered_calls() == expected


def test_a_model_that_cannot_load_frees_its_slot_and_keeps_the_call(monkeypatch):
    def _fail(**_):
        raise OSError("model missing")

    monkeypatch.setattr(noise_cancellation, "preload", _fail)
    assert _filter_of(_session()) is None

    monkeypatch.setattr(noise_cancellation, "preload", lambda **_: SimpleNamespace())
    assert _filter_of(_session()) is not None


@pytest.mark.parametrize(
    ("limit", "mode", "reported"),
    [("1", "standard", "standard"), ("0", "standard", "none"), ("1", "auto", None)],
)
def test_the_connection_event_reports_the_filter_that_runs(monkeypatch, limit, mode, reported):
    monkeypatch.setenv(noise_cancellation.MAX_CALLS_VARIABLE, limit)
    published: list[dict] = [{}]
    session = _session(mode, published=published)

    async def start():
        await session_runtime._room_options(session)
        session_runtime._publish_connection_timing(session, "pipeline")

    asyncio.run(start())

    assert published[-1]["stage"] == "connection"
    assert published[-1].get("noiseCancellation") == reported


def test_status_changes_are_published_until_release(monkeypatch):
    monkeypatch.setattr(noise_cancellation, "STATUS_INTERVAL_SECONDS", 0.001)
    published: list[dict] = [{}]
    session = _session(published=published)
    statuses = iter(["learning", "on", "on", "behind", "on"])

    async def run():
        await session_runtime._room_options(session)
        active = session.noise_cancellation
        active.audio_filter.check_status = lambda: next(statuses, "on")
        session_runtime._publish_connection_timing(session, "pipeline")
        await asyncio.sleep(0.1)
        active.release()
        await asyncio.gather(active.watcher, return_exceptions=True)
        assert active.watcher.cancelled()

    asyncio.run(run())

    states = [event["state"] for event in published if event.get("type") == "noise_cancellation.state"]
    assert states == ["on", "behind", "on"]


def _caller(locked=True, seg=1, missed=0, out=0):
    return SimpleNamespace(
        locked=locked, seg=seg, missed=missed, out=out, close=lambda: None
    )


def test_status_follows_the_audio_that_was_really_filtered():
    audio_filter = noise_cancellation.CallerFilter()
    assert audio_filter.check_status() == "learning"

    def check(**counters):
        audio_filter._caller = _caller(**counters)
        return audio_filter.check_status()

    assert check(locked=False) == "learning"
    assert check(missed=900, out=1000) == "on", "one late check follows every lock"
    assert check(missed=1900, out=2000) == "behind"
    assert check(missed=1900, out=2000) == "behind", "a muted caller keeps the last status"
    assert check(missed=1950, out=3000) == "on"
    assert check(seg=2, missed=10, out=1000) == "on", "a new microphone segment restarts the counts"
