"""Acoustic-to-acoustic voice latency benchmark (caller WAV end to first agent audio).

Run from ``apis/llmpipeline`` against a local stack after logging in with an
account that can open the given VoiceAgent flow version:

    ./venv/Scripts/python.exe -m voice_agent.benchmark \
        --flow-version-id <uuid> --wav-dir local-prompts --turns 30

Each turn publishes one fixed 16-bit PCM WAV prompt as the caller's microphone,
then waits for the first non-silent agent frame. ``t0`` is when the prompt's last
frame finished playing out of the audio source; ``t9`` is when the first agent
frame above ``--threshold`` was received. One JSON row per turn goes to
``--out`` and a p50/p90/p95 summary is printed, so the run can be pasted into
``app/features/voice_sessions/README.md``. ``t9`` is the client receive time, so
the browser-side jitter buffer is not included; the browser meter in
``@avplatform/voice-client`` measures the audible version of the same metric.
The table format mirrors ``voice_agent.latency``; it is kept separate because
this script must run without the application's database settings.

``--max-p50-ms`` and ``--max-p95-ms`` turn the run into a regression gate: it
exits ``2`` when a percentile is over its budget, when fewer than ten turns were
measured, or when any turn got no agent audio, and ``1`` when the run itself
failed. Without either flag nothing is gated.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
import wave
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from livekit import rtc

from .stress import (
    AGENT_IDENTITY_PREFIX,
    DEFAULT_ACCOUNTS_URL,
    DEFAULT_WORKSPACE_URL,
    Client,
    Session,
    _join,
    percentile,
)

CHUNK_MS = 20
DEFAULT_THRESHOLD = 500
AGENT_JOIN_TIMEOUT_S = 90.0
AGENT_TRACK_TIMEOUT_S = 30.0
MIN_GATE_TURNS = 10
GATE_FAILED_EXIT_CODE = 2


@dataclass(frozen=True)
class Prompt:
    name: str
    sample_rate: int
    channels: int
    chunks: tuple[bytes, ...]

    def frame(self, chunk: bytes) -> rtc.AudioFrame:
        samples = len(chunk) // (2 * self.channels)
        frame = rtc.AudioFrame.create(self.sample_rate, self.channels, samples)
        frame.data[:] = memoryview(chunk).cast("h")
        return frame


def load_prompts(directory: Path) -> list[Prompt]:
    paths = sorted(directory.glob("*.wav"))
    if not paths:
        raise SystemExit(f"No .wav prompts in {directory}.")
    prompts = [load_prompt(path) for path in paths]
    first = prompts[0]
    for prompt in prompts[1:]:
        if (prompt.sample_rate, prompt.channels) != (first.sample_rate, first.channels):
            raise SystemExit(
                "All WAV prompts must share the same sample rate and channel count."
            )
    return prompts


def load_prompt(path: Path) -> Prompt:
    with wave.open(str(path), "rb") as source:
        if source.getsampwidth() != 2:
            raise SystemExit(f"{path.name}: only 16-bit PCM WAV prompts are supported.")
        sample_rate = source.getframerate()
        channels = source.getnchannels()
        data = source.readframes(source.getnframes())

    bytes_per_frame = 2 * channels
    samples_per_chunk = max(1, sample_rate // 1000 * CHUNK_MS)
    total_samples = len(data) // bytes_per_frame
    chunks = tuple(
        data[offset * bytes_per_frame : (offset + samples_per_chunk) * bytes_per_frame]
        for offset in range(0, total_samples, samples_per_chunk)
    )
    if not chunks:
        raise SystemExit(f"{path.name}: the WAV prompt is empty.")
    return Prompt(path.name, sample_rate, channels, chunks)


def peak_level(frame: rtc.AudioFrame) -> int:
    return max((abs(sample) for sample in frame.data), default=0)


class AgentAudio:
    def __init__(self) -> None:
        self.levels: asyncio.Queue[tuple[float, int]] = asyncio.Queue()
        self.subscribed = asyncio.Event()
        self._tasks: set[asyncio.Task[None]] = set()

    def attach(self, track: rtc.Track) -> None:
        self.subscribed.set()
        task = asyncio.create_task(self._read(track))
        self._tasks.add(task)
        task.add_done_callback(self._done)

    def _done(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            print(f"agent audio read failed: {type(task.exception()).__name__}")

    async def aclose(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _read(self, track: rtc.Track) -> None:
        stream = rtc.AudioStream(track)
        async for event in stream:
            await self.levels.put((time.perf_counter(), peak_level(event.frame)))


class Microphone:
    def __init__(self, source: rtc.AudioSource, sample_rate: int, channels: int) -> None:
        self._source = source
        self._silence = rtc.AudioFrame.create(sample_rate, channels, sample_rate // 50)
        self._running = asyncio.Event()
        self._running.set()
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            await self._running.wait()
            await self._source.capture_frame(self._silence)
            await asyncio.sleep(CHUNK_MS / 1000)

    async def play(self, prompt: Prompt) -> float:
        self._running.clear()
        for chunk in prompt.chunks:
            await self._source.capture_frame(prompt.frame(chunk))
        await self._source.wait_for_playout()
        played_at = time.perf_counter()
        self._running.set()
        return played_at

    async def close(self) -> None:
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task


async def _wait_for_quiet(
    audio: AgentAudio, *, threshold: int, gap: float, timeout: float
) -> bool:
    deadline = time.perf_counter() + timeout
    quiet_since = time.perf_counter()
    while True:
        remaining = quiet_since + gap - time.perf_counter()
        if remaining <= 0:
            return True
        if time.perf_counter() >= deadline:
            return False
        try:
            at, level = await asyncio.wait_for(audio.levels.get(), remaining)
        except TimeoutError:
            return True
        if level >= threshold:
            quiet_since = at


async def _first_voice(
    audio: AgentAudio, *, after: float, threshold: int, timeout: float
) -> float | None:
    deadline = time.perf_counter() + timeout
    while True:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            return None
        try:
            at, level = await asyncio.wait_for(audio.levels.get(), remaining)
        except TimeoutError:
            return None
        if at >= after and level >= threshold:
            return at


def _row(turn: int, prompt: Prompt, t0: float, t9: float | None) -> dict:
    return {
        "turn": turn,
        "prompt": prompt.name,
        "first_audio_ms": round((t9 - t0) * 1000) if t9 is not None else None,
        "t0_monotonic_ms": round(t0 * 1000, 1),
        "t9_monotonic_ms": round(t9 * 1000, 1) if t9 is not None else None,
        "error": None if t9 is not None else "no agent audio before the timeout",
    }


def _latency_cell(values: list[int]) -> str:
    if not values:
        return "-"
    return (
        f"{percentile(values, 50)} / {percentile(values, 90)} /"
        f" {percentile(values, 95)} / {round(sum(values) / len(values))} / {max(values)}"
    )


def summarize(rows: list[dict]) -> str:
    values = [row["first_audio_ms"] for row in rows if row["first_audio_ms"] is not None]
    header = (
        "| turns | measured | p50 / p90 / p95 / mean / max (ms) |"
    )
    separator = "| --- | --- | --- |"
    return "\n".join(
        [
            header,
            separator,
            f"| {len(rows)} | {len(values)} | {_latency_cell(values)} |",
        ]
    )


def gate_failures(
    rows: list[dict], *, max_p50_ms: int | None, max_p95_ms: int | None
) -> list[str]:
    values = [row["first_audio_ms"] for row in rows if row["first_audio_ms"] is not None]
    failures: list[str] = []
    silent = len(rows) - len(values)
    if silent:
        failures.append(f"{silent} of {len(rows)} turns got no agent audio")
    if len(values) < MIN_GATE_TURNS:
        failures.append(
            f"{len(values)} measured turns; the gate needs at least {MIN_GATE_TURNS}"
        )
        return failures
    for name, percent, budget in (
        ("p50", 50, max_p50_ms),
        ("p95", 95, max_p95_ms),
    ):
        measured = percentile(values, percent)
        if budget is not None and measured > budget:
            failures.append(f"{name} {measured} ms is over the {budget} ms budget")
    return failures


def summarize_turn_split(rows: list[dict]) -> str:
    first = [
        row["first_audio_ms"]
        for row in rows
        if row["turn"] == 1 and row["first_audio_ms"] is not None
    ]
    warm = [
        row["first_audio_ms"]
        for row in rows
        if row["turn"] > 1 and row["first_audio_ms"] is not None
    ]
    return "\n".join(
        [
            "| turn 1 p50 / p90 / p95 / mean / max (ms)"
            " | turn 2+ p50 / p90 / p95 / mean / max (ms) |",
            "| --- | --- |",
            f"| {_latency_cell(first)} | {_latency_cell(warm)} |",
        ]
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flow-version-id", required=True)
    parser.add_argument("--wav-dir", required=True, type=Path)
    parser.add_argument("--turns", type=int, default=30)
    parser.add_argument("--out", type=Path, default=Path("voice-benchmark.jsonl"))
    parser.add_argument(
        "--threshold",
        type=int,
        default=DEFAULT_THRESHOLD,
        help="Peak int16 level that counts as audible agent audio (~0.02 RMS).",
    )
    parser.add_argument(
        "--quiet-gap",
        type=float,
        default=0.4,
        help="Seconds of agent silence required before the next prompt.",
    )
    parser.add_argument(
        "--max-p50-ms",
        type=int,
        default=None,
        help="Fail the run (exit 2) when the p50 first-audio latency is over this budget.",
    )
    parser.add_argument(
        "--max-p95-ms",
        type=int,
        default=None,
        help="Fail the run (exit 2) when the p95 first-audio latency is over this budget.",
    )
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--mode", choices=("test", "live"), default="test")
    parser.add_argument("--email", default=os.getenv("MY_EMAIL", ""))
    parser.add_argument("--password", default=os.getenv("MY_PWD", ""))
    parser.add_argument("--accounts-url", default=DEFAULT_ACCOUNTS_URL)
    parser.add_argument("--workspace-url", default=DEFAULT_WORKSPACE_URL)
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify TLS certificates; the local stack uses a self-signed certificate.",
    )
    args = parser.parse_args()
    if not args.email or not args.password:
        parser.error("--email/--password or MY_EMAIL/MY_PWD are required")
    if args.turns < 1:
        parser.error("--turns must be at least 1")
    return args


def _configure_audio(audio: AgentAudio):
    def configure(room: rtc.Room) -> None:
        def on_track_subscribed(
            track: rtc.Track, _publication: rtc.RemoteTrackPublication, participant
        ) -> None:
            if track.kind != rtc.TrackKind.KIND_AUDIO:
                return
            if not participant.identity.startswith(AGENT_IDENTITY_PREFIX):
                return
            audio.attach(track)

        room.on("track_subscribed", on_track_subscribed)

    return configure


async def run(args: argparse.Namespace) -> int:
    prompts = load_prompts(args.wav_dir)
    client = Client(args)
    await asyncio.to_thread(client.login)

    session: Session = await client.create_session()
    if not session.room_name:
        print(f"create failed: {session.error}")
        return 1

    audio = AgentAudio()
    await _join(session, AGENT_JOIN_TIMEOUT_S, configure=_configure_audio(audio))
    room = session.room
    if room is None:
        print(f"join failed: {session.error}")
        return 1

    first = prompts[0]
    source = rtc.AudioSource(first.sample_rate, first.channels)
    track = rtc.LocalAudioTrack.create_audio_track("benchmark-caller", source)
    options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    await room.local_participant.publish_track(track, options)
    microphone = Microphone(source, first.sample_rate, first.channels)
    rows: list[dict] = []

    try:
        try:
            await asyncio.wait_for(audio.subscribed.wait(), AGENT_TRACK_TIMEOUT_S)
        except TimeoutError:
            print("the agent did not publish an audio track")
            return 1

        with args.out.open("w", encoding="utf-8") as out:
            for turn in range(1, args.turns + 1):
                prompt = prompts[(turn - 1) % len(prompts)]
                if not await _wait_for_quiet(
                    audio,
                    threshold=args.threshold,
                    gap=args.quiet_gap,
                    timeout=args.timeout,
                ):
                    print(f"turn {turn}: agent still speaking; stopping")
                    break
                t0 = await microphone.play(prompt)
                t9 = await _first_voice(
                    audio,
                    after=t0,
                    threshold=args.threshold,
                    timeout=args.timeout,
                )
                row = _row(turn, prompt, t0, t9)
                rows.append(row)
                out.write(json.dumps(row) + "\n")
                out.flush()
                measured = row["first_audio_ms"]
                print(
                    f"turn {turn}: {measured} ms"
                    if measured is not None
                    else f"turn {turn}: no agent audio"
                )
    finally:
        await microphone.close()
        await audio.aclose()
        await room.disconnect()

    print()
    print(summarize(rows))
    print()
    print(summarize_turn_split(rows))
    print()
    print(f"rows written to {args.out}")
    if not any(row["first_audio_ms"] is not None for row in rows):
        return 1
    if args.max_p50_ms is None and args.max_p95_ms is None:
        return 0

    failures = gate_failures(
        rows, max_p50_ms=args.max_p50_ms, max_p95_ms=args.max_p95_ms
    )
    if failures:
        print()
        print("gate FAILED:")
        for failure in failures:
            print(f"- {failure}")
        return GATE_FAILED_EXIT_CODE
    print()
    print("gate passed")
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(run(_parse_args())))


if __name__ == "__main__":
    main()
