r"""Stress-test voice agent calls through the Workspace API.

Enhancements over the original cycle runner:
- configurable concurrent sessions, ramp-up, duration, and concurrency limits
- agent_id-based config (with backward-compatible agent name resolution)
- auto-terminate each call N seconds after LiveKit connection
- predefined/custom conversation messages with multiple turns (random/sequential)
- one turn at a time: send a message, wait for the agent reply to finish, then send the next
- publishes real WAV audio, captures AI audio energy, validates responses
- per-session detailed records, per-turn conversation validation, session logs
- aggregate HTML/JSON/CSV reports with latency, failures, concurrency, charts

SETUP
-----
1. Use the llmpipeline virtualenv (httpx + livekit).
2. Create a local JSON config (local-* is gitignored; may contain credentials):

   {
     "base_url": "https://uat-avintra.aventisia.com",
     "agents": [{"agent_id": "<flowVersionId>", "name": "Support"}],
     "tokens": ["..."],
     "concurrency": 2,
     "ramp_up_seconds": 10,
     "test_duration_seconds": 60,
     "call_duration_seconds": 30,
     "conversation_messages": [
       {"text": "Hello, I need help.", "audio_file": "./audio/hello.wav"}
     ],
     "message_selection": "sequential",
     "conversation_turns": 2,
     "audio_dir": "./audio",
     "report_dir": "local-logs/voice-stress/runs/manual"
   }

   Backward compatible: `agents` may be name strings; `iterations` still works.
   Auth: `tokens` or `users` [{email,password}]. Never commit configs with secrets.
   Concurrency: the requested value is attempted; the target's MAX_ACTIVE_VOICE_SESSIONS_PER_USER
   (default 50) decides how many of those calls the backend accepts.

3. Run:
   apis/llmpipeline/venv/Scripts/python.exe scripts/voice_agent_stress.py --config <full-path>

Reports: report.html, report.json, report.csv, results.jsonl, session-logs/.
"""

from __future__ import annotations

import argparse
import array
import asyncio
import csv
import json
import math
import random
import statistics
import sys
import time
import uuid
import wave
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from livekit import rtc

AGENT_STATES = {"listening", "speaking"}
CREATE_PATH = "/assist/voice/sessions"
RUNS_DIR = Path("local-logs/voice-stress/runs")
# Documented WorkspaceAPIs default; the backend is authoritative and UAT raises this for load tests.
BACKEND_DEFAULT_VOICE_SESSIONS_PER_USER = 50
LISTEN_TIMEOUT_S = 90
CONNECT_TIMEOUT_S = 30
REQUEST_TIMEOUT_S = 60
DEFAULT_TURN_TIMEOUT_S = 45
DEFAULT_INTRO_TIMEOUT_S = 60
DEFAULT_RESPONSE_SILENCE_MS = 1500
DEFAULT_SPEECH_THRESHOLD_RMS = 250
MIN_TURN_RESPONSE_WINDOW_S = 2.0
INTRO_ALLOWANCE_S = 5.0
RESPONSE_ALLOWANCE_S = 8.0
SAMPLE_RATE = 48_000
CHANNELS = 1
FRAME_MS = 20
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000

try:
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        import audioop

    def pcm_rms(data: bytes) -> float:
        return float(audioop.rms(data, 2))
except ImportError:
    def pcm_rms(data: bytes) -> float:
        samples = array.array("h")
        samples.frombytes(data)
        if not samples:
            return 0.0
        return math.sqrt(sum(sample * sample for sample in samples) / len(samples))


class CycleError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail


@dataclass
class Lease:
    label: str
    token: str = ""
    email: str | None = None
    password: str | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def can_refresh(self) -> bool:
        return bool(self.email and self.password)


@dataclass(frozen=True)
class MessageSpec:
    text: str
    audio_file: str | None = None


@dataclass
class RunConfig:
    target: str
    workspace_url: str
    accounts_url: str
    verify_tls: bool
    iterations: int
    concurrency: int
    ramp_up_seconds: float
    test_duration_seconds: float | None
    call_duration_seconds: float | None
    conversation_turns: int
    message_selection: str
    messages: list[MessageSpec]
    audio_dir: Path | None
    config_dir: Path | None
    speech_threshold_rms: int
    response_silence_ms: int
    turn_timeout_seconds: float
    intro_timeout_seconds: float
    agent_specs: list[dict[str, Any]]
    leases: list[Lease]
    report_dir: Path
    max_concurrency: int

    @property
    def agent_names(self) -> list[str]:
        names: list[str] = []
        for spec in self.agent_specs:
            name = str(spec.get("name") or spec.get("agent_id") or spec.get("flow_version_id") or "agent")
            names.append(name)
        return names


def positive_int(raw: dict, key: str, default: int, minimum: int = 1) -> int:
    try:
        value = int(raw.get(key, default))
    except (TypeError, ValueError):
        raise SystemExit(f"{key} must be an integer")
    if value < minimum:
        raise SystemExit(f"{key} must be >= {minimum}")
    return value


def positive_float(raw: dict, key: str, default: float, minimum: float = 0.0) -> float:
    try:
        value = float(raw.get(key, default))
    except (TypeError, ValueError):
        raise SystemExit(f"{key} must be a number")
    if value < minimum:
        raise SystemExit(f"{key} must be >= {minimum}")
    return value


def derive_api_urls(base_url: str, accounts_override: str | None) -> tuple[str, str]:
    base = base_url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise SystemExit("base_url must start with http:// or https://")
    if base.endswith("/workspace/api"):
        workspace = base
        accounts = base[: -len("/workspace/api")] + "/accounts/api"
    elif base.endswith("/accounts/api"):
        accounts = base
        workspace = base[: -len("/accounts/api")] + "/workspace/api"
    else:
        workspace = base + "/workspace/api"
        accounts = base + "/accounts/api"
    if accounts_override:
        accounts = accounts_override.strip().rstrip("/")
    return workspace, accounts


def _parse_agent_specs(raw: dict) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for item in raw.get("agents") or []:
        if isinstance(item, str):
            name = item.strip()
            if not name:
                raise SystemExit("agents must be names or objects with agent_id/name")
            specs.append({"name": name})
            continue
        if not isinstance(item, dict):
            raise SystemExit("agents must be names or objects with agent_id/name")
        agent_id = str(item.get("agent_id") or item.get("flow_version_id") or item.get("id") or "").strip()
        name = str(item.get("name") or item.get("agent_name") or agent_id).strip()
        if not agent_id and not name:
            raise SystemExit("agent entries need agent_id or name")
        spec: dict[str, Any] = {"name": name}
        if agent_id:
            spec["agent_id"] = agent_id
        if item.get("space_id"):
            spec["space_id"] = str(item["space_id"])
        if item.get("mode"):
            spec["mode"] = str(item["mode"])
        specs.append(spec)
    if not specs:
        raise SystemExit("config needs at least one agent")
    # de-dupe by identity
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for spec in specs:
        key = str(spec.get("agent_id") or spec.get("name")).casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(spec)
    return unique


def _parse_messages(raw: dict) -> list[MessageSpec]:
    msgs: list[MessageSpec] = []
    source = raw.get("conversation_messages") or raw.get("user_inputs") or raw.get("messages") or []
    for item in source:
        if isinstance(item, str):
            text = item.strip()
            if text:
                msgs.append(MessageSpec(text=text))
            continue
        if isinstance(item, dict):
            text = str(item.get("text") or item.get("message") or item.get("input") or "").strip()
            audio_file = item.get("audio_file") or item.get("audio") or item.get("wav")
            audio_file = str(audio_file).strip() if audio_file else None
            if text or audio_file:
                msgs.append(MessageSpec(text=text or (Path(audio_file).stem if audio_file else "message"), audio_file=audio_file))
    return msgs


def build_config(raw: dict, iterations: int | None, overrides: dict) -> RunConfig:
    overrides = {k: v for k, v in overrides.items() if v is not None}
    base_url = str(overrides.get("base_url") or raw.get("base_url") or "").strip()
    if not base_url:
        raise SystemExit("config needs base_url")
    workspace_url, accounts_url = derive_api_urls(base_url, raw.get("accounts_base_url"))

    agent_specs = _parse_agent_specs(raw)

    tokens = [str(t).strip() for t in raw.get("tokens") or [] if str(t).strip()]
    leases = [Lease(label=f"token-{i + 1}", token=t) for i, t in enumerate(tokens)]
    for i, user in enumerate(raw.get("users") or []):
        email = str(user.get("email") or "").strip()
        password = str(user.get("password") or "")
        if not email or not password:
            raise SystemExit(f"user-{i + 1} needs email and password")
        leases.append(Lease(label=f"user-{i + 1}", email=email, password=password))
    if not leases:
        raise SystemExit("config needs tokens or users")

    if iterations is None:
        iterations = raw.get("iterations")
    if iterations is None and raw.get("test_duration_seconds") is None and overrides.get("test_duration_seconds") is None:
        raise SystemExit("config needs iterations or test_duration_seconds")
    if iterations is None:
        iterations = 1
    iterations = int(iterations)
    if iterations < 1:
        raise SystemExit("iterations must be >= 1")

    concurrency = positive_int({**raw, **overrides}, "concurrency", 1)
    max_concurrency = positive_int({**raw, **overrides}, "max_concurrency", max(concurrency, 1))
    if concurrency > max_concurrency:
        raise SystemExit(f"concurrency ({concurrency}) exceeds max_concurrency ({max_concurrency})")

    ramp_up_seconds = positive_float({**raw, **overrides}, "ramp_up_seconds", 0.0)
    test_duration_seconds = raw.get("test_duration_seconds", overrides.get("test_duration_seconds"))
    test_duration_seconds = float(test_duration_seconds) if test_duration_seconds is not None else None
    if test_duration_seconds is not None and test_duration_seconds <= 0:
        raise SystemExit("test_duration_seconds must be > 0")

    call_duration_seconds = raw.get("call_duration_seconds", raw.get("auto_terminate_seconds", raw.get("call_end_after_seconds")))
    call_duration_seconds = overrides.get("call_duration_seconds", call_duration_seconds)
    call_duration_seconds = float(call_duration_seconds) if call_duration_seconds is not None else None
    if call_duration_seconds is not None and call_duration_seconds <= 0:
        raise SystemExit("call_duration_seconds must be > 0")

    message_selection = str(raw.get("message_selection") or "sequential").strip().lower()
    if message_selection not in {"sequential", "random"}:
        raise SystemExit("message_selection must be sequential or random")

    messages = _parse_messages(raw)
    turns_raw = overrides.get("conversation_turns", raw.get("conversation_turns"))
    if turns_raw is None and messages:
        conversation_turns = len(messages)
    else:
        conversation_turns = positive_int({**raw, **overrides}, "conversation_turns", len(messages) if messages else 1)
    audio_dir_raw = raw.get("audio_dir") or raw.get("audio_directory")
    audio_dir = Path(str(audio_dir_raw)).resolve() if audio_dir_raw else None
    config_path_raw = overrides.get("config_path") or raw.get("config_path")
    config_dir = Path(str(config_path_raw)).resolve().parent if config_path_raw else None

    speech_threshold_rms = positive_int(raw, "speech_threshold_rms", DEFAULT_SPEECH_THRESHOLD_RMS, minimum=1)
    response_silence_ms = positive_int(raw, "response_silence_ms", DEFAULT_RESPONSE_SILENCE_MS, minimum=100)
    turn_timeout_seconds = positive_float(raw, "turn_timeout_seconds", DEFAULT_TURN_TIMEOUT_S, minimum=1)
    intro_timeout_seconds = positive_float(raw, "intro_timeout_seconds", DEFAULT_INTRO_TIMEOUT_S, minimum=1)

    report_dir_value = overrides.get("report_dir") or raw.get("report_dir")
    report_dir = Path(str(report_dir_value)) if report_dir_value else RUNS_DIR / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    return RunConfig(
        target=base_url.rstrip("/"),
        workspace_url=workspace_url,
        accounts_url=accounts_url,
        verify_tls=bool(raw.get("verify_tls", True)),
        iterations=iterations,
        concurrency=concurrency,
        ramp_up_seconds=ramp_up_seconds,
        test_duration_seconds=test_duration_seconds,
        call_duration_seconds=call_duration_seconds,
        conversation_turns=conversation_turns,
        message_selection=message_selection,
        messages=messages,
        audio_dir=audio_dir,
        config_dir=config_dir,
        speech_threshold_rms=speech_threshold_rms,
        response_silence_ms=response_silence_ms,
        turn_timeout_seconds=turn_timeout_seconds,
        intro_timeout_seconds=intro_timeout_seconds,
        agent_specs=agent_specs,
        leases=leases,
        report_dir=report_dir,
        max_concurrency=max_concurrency,
    )


# ---------- audio helpers ----------

@dataclass(frozen=True)
class AudioClip:
    path: Path
    samples: array.array
    duration_ms: int
    label: str


def _decode_wav(path: Path, target_rate: int = SAMPLE_RATE) -> array.array:
    try:
        with wave.open(str(path), "rb") as handle:
            channels = handle.getnchannels()
            width = handle.getsampwidth()
            source_rate = handle.getframerate()
            frames = handle.getnframes()
            raw = handle.readframes(frames)
    except (OSError, wave.Error) as exc:
        raise SystemExit(f"cannot read WAV {path}: {exc}") from exc
    if width != 2:
        raise SystemExit(f"{path} must be 16-bit PCM, found {width * 8}-bit")
    if channels not in (1, 2):
        raise SystemExit(f"{path} must be mono or stereo")
    samples = array.array("h")
    samples.frombytes(raw)
    if channels == 2:
        mono = array.array("h")
        for i in range(0, len(samples) - 1, 2):
            mono.append((samples[i] + samples[i + 1]) // 2)
        samples = mono
    if source_rate != target_rate:
        length = max(1, round(len(samples) * target_rate / source_rate))
        resampled = array.array("h", [0]) * length
        ratio = source_rate / target_rate
        for i in range(length):
            pos = i * ratio
            low = int(pos)
            high = min(low + 1, len(samples) - 1)
            frac = pos - low
            resampled[i] = int(samples[low] * (1 - frac) + samples[high] * frac)
        samples = resampled
    return samples


class AudioBank:
    def __init__(self, config: RunConfig, seed: int = 690):
        self._clips: list[AudioClip] = []
        self._rng_seed = seed
        files: list[tuple[Path, str]] = []
        missing: list[str] = []
        for msg in config.messages:
            if msg.audio_file:
                raw = Path(msg.audio_file)
                candidates: list[Path] = []
                if raw.is_absolute():
                    candidates = [raw]
                else:
                    candidates = [(Path.cwd() / raw).resolve()]
                    if config.config_dir:
                        candidates.append((config.config_dir / raw).resolve())
                    if config.audio_dir:
                        candidates.append((config.audio_dir / raw).resolve())
                        candidates.append((config.audio_dir / raw.name).resolve())
                    candidates.append((Path.cwd() / "local-logs" / "voice-stress" / "audio" / raw.name).resolve())
                    candidates.append((Path(__file__).resolve().parent / "voice_stress" / "audio" / raw.name).resolve())
                pth = next((c for c in candidates if c.exists()), None)
                if pth is None:
                    missing.append(msg.audio_file)
                else:
                    files.append((pth, msg.text))
        if not files and config.audio_dir and config.audio_dir.exists():
            for pth in sorted(config.audio_dir.glob("*.wav")):
                files.append((pth, pth.stem))
        if not files:
            # A synthetic tone is not speech: the agent's STT ignores it and the turn fails as no_ai_response.
            if not config.messages:
                raise SystemExit(
                    "config has no user_inputs/conversation_messages: add at least one entry with "
                    '{"text": "...", "audio_file": "<path to .wav>"}'
                )
            detail = f" (not found: {', '.join(missing)})" if missing else ""
            raise SystemExit(
                f"no playable user audio{detail}: set user_inputs[].audio_file to a .wav file, "
                "or point audio_dir at a folder containing .wav files"
            )
        if missing:
            print(f"warning: audio_file not found, skipped: {', '.join(missing)}", file=sys.stderr, flush=True)
        for pth, label in files:
            samples = _decode_wav(pth)
            self._clips.append(AudioClip(path=pth, samples=samples, duration_ms=round(len(samples) * 1000 / SAMPLE_RATE), label=label))

    @property
    def clips(self) -> list[AudioClip]:
        return self._clips

    def pick(self, user_index: int, turn: int, selection: str) -> AudioClip:
        if selection == "random":
            rng = random.Random(self._rng_seed + user_index * 1000 + turn)
            return rng.choice(self._clips)
        return self._clips[(user_index + turn) % len(self._clips)]


class AudioPublisher:
    def __init__(self, room: rtc.Room):
        self._room = room
        self._source = rtc.AudioSource(SAMPLE_RATE, CHANNELS)
        self._track = rtc.LocalAudioTrack.create_audio_track("microphone", self._source)
        self._publication: rtc.LocalTrackPublication | None = None

    async def start(self) -> None:
        options = rtc.TrackPublishOptions()
        options.source = rtc.TrackSource.SOURCE_MICROPHONE
        self._publication = await self._room.local_participant.publish_track(self._track, options)

    async def speak(self, samples: array.array, realtime: bool = True) -> int:
        started = time.perf_counter()
        sent = 0
        for offset in range(0, len(samples), FRAME_SAMPLES):
            chunk = samples[offset : offset + FRAME_SAMPLES]
            if len(chunk) < FRAME_SAMPLES:
                chunk.extend([0] * (FRAME_SAMPLES - len(chunk)))
            frame = rtc.AudioFrame.create(SAMPLE_RATE, CHANNELS, FRAME_SAMPLES)
            frame.data[:] = chunk
            await self._source.capture_frame(frame)
            sent += FRAME_SAMPLES
            if realtime:
                target = started + sent / SAMPLE_RATE
                delay = target - time.perf_counter()
                if delay > 0:
                    await asyncio.sleep(delay)
        return round(sent * 1000 / SAMPLE_RATE)

    async def silence(self, milliseconds: int, realtime: bool = True) -> None:
        if milliseconds <= 0:
            return
        frames = max(1, round(milliseconds / FRAME_MS))
        started = time.perf_counter()
        for i in range(frames):
            frame = rtc.AudioFrame.create(SAMPLE_RATE, CHANNELS, FRAME_SAMPLES)
            frame.data[:] = array.array("h", [0]) * FRAME_SAMPLES
            await self._source.capture_frame(frame)
            if realtime:
                target = started + (i + 1) * FRAME_MS / 1000
                delay = target - time.perf_counter()
                if delay > 0:
                    await asyncio.sleep(delay)

    async def close(self) -> None:
        if self._publication is None:
            return
        try:
            await asyncio.wait_for(self._room.local_participant.unpublish_track(self._publication.sid), timeout=5)
        except Exception:
            pass
        self._publication = None


@dataclass
class SpeechSegment:
    started_at: float
    ended_at: float
    speech_ms: int
    frames: list[bytes] = field(default_factory=list)


@dataclass
class TurnResponse:
    first_audio_ms: int | None
    duration_ms: int
    speech_ms: int
    completed: bool
    audio_path: Path | None = None


class ResponseTracker:
    def __init__(self, threshold_rms: int, silence_ms: int, *, min_speech_ms: int = 160, capture: bool = False, capture_dir: Path | None = None):
        self._threshold = threshold_rms
        self._silence = silence_ms / 1000
        self._min_speech = min_speech_ms / 1000
        self._capture = capture
        self._capture_dir = capture_dir
        self._events: asyncio.Queue[tuple[str, float]] = asyncio.Queue()
        self._speaking = False
        self._segment_start = 0.0
        self._last_speech = 0.0
        self._speech_ms = 0
        self._frames: list[bytes] = []
        self._quiet = asyncio.Event()
        self._quiet.set()
        self.received_audio_ms = 0
        self.speech_ms = 0
        self.speech_starts = 0
        self.segments: list[SpeechSegment] = []

    @property
    def speaking(self) -> bool:
        return self._speaking

    def feed(self, data: bytes, now: float, duration_ms: int) -> None:
        self.received_audio_ms += duration_ms
        rms = pcm_rms(data)
        if rms >= self._threshold:
            self.speech_ms += duration_ms
            self._last_speech = now
            if not self._speaking:
                self._speaking = True
                self._segment_start = now
                self._speech_ms = duration_ms
                self._frames = [data] if self._capture else []
                self._quiet.clear()
                self._events.put_nowait(("start", now))
                self.speech_starts += 1
            else:
                self._speech_ms += duration_ms
                if self._capture:
                    self._frames.append(data)
            return
        if self._speaking and now - self._last_speech >= self._silence:
            self._finish(now)

    def _finish(self, now: float) -> None:
        self._speaking = False
        segment = SpeechSegment(started_at=self._segment_start, ended_at=now, speech_ms=self._speech_ms, frames=self._frames)
        self.segments.append(segment)
        self._events.put_nowait(("end", now))
        self._frames = []
        if now - self._last_speech >= self._silence:
            self._quiet.set()

    async def wait_quiet(self, timeout: float) -> bool:
        if self._quiet.is_set() and not self._speaking:
            return True
        try:
            await asyncio.wait_for(self._quiet.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def wait_first_speech(self, timeout: float) -> bool:
        deadline = time.perf_counter() + timeout
        while self.speech_starts == 0:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(0.05, remaining))
        return True

    def drain(self) -> None:
        while True:
            try:
                self._events.get_nowait()
            except asyncio.QueueEmpty:
                return

    async def wait_response(self, response_after: float, speech_ended_at: float, timeout: float) -> TurnResponse:
        deadline = time.perf_counter() + timeout
        first_audio: float | None = None

        def latency_ms(at: float) -> int:
            # Agents may answer while the user WAV is still playing (trailing silence),
            # so measure from when we started sending for early responses.
            reference = speech_ended_at if at >= speech_ended_at else response_after
            return max(0, round((at - reference) * 1000))

        def result(completed: bool, segment: SpeechSegment | None = None) -> TurnResponse:
            if segment is None:
                return TurnResponse(first_audio_ms=latency_ms(first_audio) if first_audio is not None else None, duration_ms=0, speech_ms=0, completed=False)
            return TurnResponse(
                first_audio_ms=latency_ms(first_audio if first_audio is not None else segment.started_at),
                duration_ms=round((segment.ended_at - segment.started_at) * 1000),
                speech_ms=segment.speech_ms,
                completed=completed,
            )

        while True:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                return result(False)
            try:
                kind, at = await asyncio.wait_for(self._events.get(), timeout=remaining)
            except asyncio.TimeoutError:
                return result(False)
            if kind == "start":
                if at >= response_after - 0.25 and first_audio is None:
                    first_audio = at
                continue
            segment = self.segments[-1] if self.segments else None
            if segment is None or segment.started_at < response_after - 0.25:
                continue
            if segment.speech_ms < self._min_speech * 1000:
                # A blip shorter than min_speech is noise, not a reply; keep waiting for the real answer.
                continue
            return result(True, segment)


async def wait_turn_or_agent_exit(
    tracker: ResponseTracker,
    response_after: float,
    speech_ended_at: float,
    timeout: float,
    agent_left: asyncio.Event,
) -> tuple[TurnResponse, bool]:
    turn_task = asyncio.create_task(tracker.wait_response(response_after, speech_ended_at, timeout))
    left_task = asyncio.create_task(agent_left.wait())
    done, pending = await asyncio.wait({turn_task, left_task}, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    if turn_task in done:
        return turn_task.result(), False
    return TurnResponse(first_audio_ms=None, duration_ms=0, speech_ms=0, completed=False), True


async def consume_agent_track(track: rtc.Track, tracker: ResponseTracker, on_disconnect=None) -> None:
    stream = rtc.AudioStream(track)
    try:
        async for event in stream:
            data = bytes(event.frame.data)
            tracker.feed(data, time.perf_counter(), round(event.frame.duration * 1000))
    except asyncio.CancelledError:
        raise
    except Exception:
        if on_disconnect is not None:
            on_disconnect()
    finally:
        try:
            await stream.aclose()
        except Exception:
            pass


# ---------- utils / auth / API ----------

def elapsed_ms(started: float) -> int:
    return int(round((time.perf_counter() - started) * 1000))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def login(client: httpx.AsyncClient, accounts_url: str, lease: Lease) -> None:
    try:
        response = await client.post(
            f"{accounts_url}/auth/login",
            json={"email": lease.email, "pwd": lease.password},
            timeout=REQUEST_TIMEOUT_S,
        )
    except httpx.HTTPError as exc:
        raise CycleError("login_error", f"{lease.label}: {exc}") from exc
    if response.status_code != 200:
        raise CycleError(f"login_http_{response.status_code}", f"{lease.label}: {response.text[:200]}")
    data = (response.json() or {}).get("data") or {}
    token = data.get("accessToken")
    if not token:
        raise CycleError("login_no_token", f"{lease.label}: login returned no accessToken")
    lease.token = str(token)


async def refresh_lease(client: httpx.AsyncClient, config: RunConfig, lease: Lease) -> None:
    async with lease.lock:
        await login(client, config.accounts_url, lease)


async def authed_request(client: httpx.AsyncClient, config: RunConfig, lease: Lease, method: str, url: str, body: dict | None = None, params: dict | None = None, space_id: str | None = None) -> httpx.Response:
    response: httpx.Response | None = None
    for attempt in range(2):
        headers = {"Authorization": f"Bearer {lease.token}"}
        if space_id:
            headers["X-Space-Id"] = space_id
        try:
            response = await client.request(method, url, headers=headers, json=body, params=params, timeout=REQUEST_TIMEOUT_S)
        except httpx.HTTPError as exc:
            raise CycleError("http_error", str(exc)) from exc
        if response.status_code == 401 and attempt == 0 and lease.can_refresh:
            await refresh_lease(client, config, lease)
            continue
        return response
    assert response is not None
    return response


async def discover_scopes(client: httpx.AsyncClient, config: RunConfig, lease: Lease) -> list[str | None]:
    scopes: list[str | None] = [None]
    response = await authed_request(client, config, lease, "GET", f"{config.accounts_url}/space/list")
    if response.status_code != 200:
        return scopes
    for space in (response.json() or {}).get("data") or []:
        if space.get("id") and not space.get("isDisabled"):
            scopes.append(str(space["id"]))
    return scopes


async def list_voice_flows(client: httpx.AsyncClient, config: RunConfig, lease: Lease) -> list[dict[str, str | None]]:
    flows: list[dict[str, str | None]] = []
    seen: set[str] = set()
    failures: list[str] = []
    for space_id in await discover_scopes(client, config, lease):
        for path in ("/flow/list", "/flow/list/shared"):
            response = await authed_request(client, config, lease, "GET", f"{config.workspace_url}{path}", space_id=space_id)
            if response.status_code != 200:
                failures.append(f"{path} {response.status_code}")
                continue
            for flow in (response.json() or {}).get("data") or []:
                flow_type = flow.get("type")
                if flow_type not in ("VoiceAgent", 3):
                    continue
                flow_id = str(flow.get("id") or "")
                if not flow_id or flow_id in seen:
                    continue
                seen.add(flow_id)
                flows.append({"id": flow_id, "name": str(flow.get("name") or ""), "space_id": space_id})
    if not flows and failures:
        raise SystemExit(f"could not list voice agents; check base_url/credential ({' / '.join(sorted(set(failures)))})")
    return flows


async def list_versions(client: httpx.AsyncClient, config: RunConfig, lease: Lease, flow: dict[str, str | None]) -> list[dict]:
    response = await authed_request(client, config, lease, "GET", f"{config.workspace_url}/flow-version/list/{flow['id']}", space_id=flow["space_id"])
    if response.status_code != 200:
        raise CycleError(f"version_list_http_{response.status_code}", f"{flow.get('name') or flow['id']}: {response.text[:200]}")
    return (response.json() or {}).get("data") or []


def normalize_name(value: str) -> str:
    return " ".join(value.split()).casefold()


async def resolve_agents(client: httpx.AsyncClient, config: RunConfig, lease: Lease) -> list[dict[str, str | None]]:
    flows: list[dict[str, str | None]] | None = None
    versions_by_flow: dict[str, list[dict]] = {}
    resolved: list[dict[str, str | None]] = []

    async def ensure_flows() -> list[dict[str, str | None]]:
        nonlocal flows
        if flows is None:
            flows = await list_voice_flows(client, config, lease)
        return flows

    for spec in config.agent_specs:
        agent_id = str(spec.get("agent_id") or "").strip()
        name = str(spec.get("name") or agent_id).strip()
        mode_override = str(spec.get("mode") or "").strip() or None
        space_override = str(spec.get("space_id") or "").strip() or None

        if agent_id:
            # Direct agent/flow-version ID: try to find it in visible flows/versions for metadata; fall back to using it directly.
            found = None
            for flow in await ensure_flows():
                flow_id = str(flow["id"])
                if flow_id not in versions_by_flow:
                    versions_by_flow[flow_id] = await list_versions(client, config, lease, flow)
                for version in versions_by_flow[flow_id]:
                    if str(version.get("id") or "") == agent_id:
                        found = (flow, version)
                        break
                if found:
                    break
            if found:
                flow, version = found
                resolved.append({
                    "name": name or str(flow.get("name") or agent_id),
                    "agent_id": agent_id,
                    "flow_version_id": agent_id,
                    "mode": mode_override or ("live" if version.get("isPublished") else "test"),
                    "space_id": space_override or flow.get("space_id"),
                    "version_number": version.get("versionNumber"),
                })
            else:
                # Use directly - caller provided flow_version_id/agent_id.
                resolved.append({
                    "name": name or agent_id,
                    "agent_id": agent_id,
                    "flow_version_id": agent_id,
                    "mode": mode_override or "test",
                    "space_id": space_override,
                    "version_number": None,
                })
            continue

        # Name-based resolution (backward compatible)
        all_flows = await ensure_flows()
        by_name: dict[str, list[dict[str, str | None]]] = {}
        for flow in all_flows:
            by_name.setdefault(normalize_name(str(flow["name"])), []).append(flow)
        matches = by_name.get(normalize_name(name)) or []
        best: tuple[int, str, dict, dict[str, str | None]] | None = None
        for flow in matches:
            flow_id = str(flow["id"])
            if flow_id not in versions_by_flow:
                versions_by_flow[flow_id] = await list_versions(client, config, lease, flow)
            for version in versions_by_flow[flow_id]:
                if version.get("isArchived"):
                    continue
                candidate = (int(version.get("versionNumber") or 0), str(version.get("createdOn") or ""), version, flow)
                if best is None or candidate[:2] > best[:2]:
                    best = candidate
        if best is None:
            available = sorted({str(f["name"]) for f in all_flows})
            hint = ", ".join(available[:25]) if available else "none visible"
            raise SystemExit(f"voice agent name not found: {name} (available: {hint})")
        version, flow = best[2], best[3]
        flow_version_id = str(version["id"])
        resolved.append({
            "name": name,
            "agent_id": flow_version_id,
            "flow_version_id": flow_version_id,
            "mode": mode_override or ("live" if version.get("isPublished") else "test"),
            "space_id": space_override or flow.get("space_id"),
            "version_number": version.get("versionNumber"),
        })

    if not resolved:
        raise SystemExit("no agents resolved")
    return resolved


# ---------- session execution ----------

class SessionLogger:
    def __init__(self, path: Path, virtual_user: str, agent_id: str, session_label: str):
        self.path = path
        self.virtual_user = virtual_user
        self.agent_id = agent_id
        self.session_label = session_label
        self._lock = asyncio.Lock()
        self.lines: list[str] = []
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def log(self, message: str, turn: int | None = None) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        turn_tag = f"[TURN-{turn:03d}]" if turn is not None else f"[{self.agent_id[:12]}]"
        line = f"[{ts}] [{self.virtual_user}] {turn_tag} {message}"
        self.lines.append(line)
        async with self._lock:
            with self.path.open("a", encoding="utf-8") as h:
                h.write(line + "\n")


async def disconnect_room(room: rtc.Room) -> None:
    try:
        await asyncio.wait_for(room.disconnect(), timeout=10)
    except Exception:
        pass


async def wait_for_agent(room: rtc.Room, timeout_s: float, started: float) -> tuple[str, int | None]:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    joined_ms: int | None = None
    while loop.time() < deadline:
        for participant in room.remote_participants.values():
            attrs = participant.attributes or {}
            state = attrs.get("lk.agent.state")
            if joined_ms is None and (state is not None or participant.identity.startswith("agent-")):
                joined_ms = elapsed_ms(started)
            if state in AGENT_STATES:
                return state, joined_ms
        await asyncio.sleep(0.25)
    if joined_ms is not None:
        raise CycleError("listen_timeout", f"agent joined but never reported listening/speaking within {timeout_s:.0f}s")
    raise CycleError("agent_not_joined", f"no agent participant within {timeout_s:.0f}s")


def _redact_text(text: str) -> str:
    # Do not store credentials/tokens; conversation messages are user-provided text but may be sensitive in some contexts.
    # Keep as-is except obvious token-like patterns are not expected here; we avoid logging auth headers.
    return text


@dataclass
class ActiveTracker:
    count: int = 0
    peak: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    started_at: float = field(default_factory=time.perf_counter)

    async def change(self, delta: int, label: str) -> int:
        async with self.lock:
            self.count += delta
            if self.count > self.peak:
                self.peak = self.count
            self.timeline.append({
                "t": round(time.perf_counter() - self.started_at, 3),
                "active": self.count,
                "event": label,
            })
            return self.count


async def run_session(
    client: httpx.AsyncClient,
    config: RunConfig,
    lease: Lease,
    agent: dict[str, str | None],
    session_index: int,
    audio_bank: AudioBank,
    tracker_active: ActiveTracker,
    run_id: str,
) -> dict:
    started_wall = datetime.now(timezone.utc)
    started = time.perf_counter()
    vu = f"VU-{session_index:03d}"
    agent_id = str(agent.get("agent_id") or agent.get("flow_version_id") or "")
    session_log_path = config.report_dir / "session-logs" / f"{vu}-{agent_id[:8] or 'agent'}.log"
    slog = SessionLogger(session_log_path, vu, agent_id or "agent", str(session_index))

    row: dict[str, Any] = {
        "test_run_id": run_id,
        "session_id": "",
        "agent_id": agent_id,
        "agent_name": agent.get("name") or "",
        "user_id": lease.label,
        "virtual_user_number": session_index,
        "session_creation_timestamp": started_wall.isoformat(),
        "session_creation_duration_ms": None,
        "livekit_connection_timestamp": None,
        "livekit_connection_duration_ms": None,
        "agent_join_timestamp": None,
        "agent_join_duration_ms": None,
        "agent_ready_ms": None,
        "call_start_timestamp": None,
        "call_end_timestamp": None,
        "actual_call_duration_ms": None,
        "configured_call_timeout_seconds": config.call_duration_seconds,
        "conversation_turns_attempted": 0,
        "conversation_turns_successful": 0,
        "conversation_turns_failed": 0,
        "conversation_turns": [],
        "user_audio_publishing_status": "not_started",
        "ai_audio_receiving_status": "not_started",
        "ai_response_latencies_ms": [],
        "session_completion_status": "failed",
        "disconnection_reason": "",
        "error_category": "",
        "error_details": "",
        # compatibility fields
        "iteration": session_index,
        "agent": agent.get("name") or "",
        "flow_version_id": agent.get("flow_version_id"),
        "version_number": agent.get("version_number"),
        "mode": agent.get("mode"),
        "space_id": agent.get("space_id") or "",
        "auth": lease.label,
        "started_at": started_wall.isoformat(),
        "result": "failed",
        "error": "",
        "error_detail": "",
        "create_status": None,
        "end_status": None,
        "fallback_end_status": None,
        "conversation_id": "",
        "room_name": "",
        "agent_joined_ms": None,
        "agent_state": "",
        "create_ms": None,
        "connect_ms": None,
        "listen_ms": None,
        "end_ms": None,
        "total_ms": None,
    }

    room: rtc.Room | None = None
    conversation_id: str | None = None
    end_done = False
    publisher: AudioPublisher | None = None
    audio_tasks: list[asyncio.Task] = []
    active_changed = False
    response_tracker: ResponseTracker | None = None

    def set_error(category: str, code: str, detail: str = "") -> None:
        row["error_category"] = category
        row["error"] = code
        row["error_detail"] = detail
        row["error_details"] = detail

    try:
        await slog.log("Session creation started")
        await tracker_active.change(1, f"start:{vu}")
        active_changed = True
        agent_left = asyncio.Event()

        create_started = time.perf_counter()
        response = await authed_request(
            client, config, lease, "POST", f"{config.workspace_url}{CREATE_PATH}",
            {"flowVersionId": agent["flow_version_id"], "mode": agent["mode"]},
            space_id=agent.get("space_id"),
        )
        row["create_status"] = response.status_code
        row["session_creation_duration_ms"] = elapsed_ms(create_started)
        row["create_ms"] = row["session_creation_duration_ms"]
        if response.status_code != 200:
            category = "authentication" if response.status_code in (401, 403) else "session_creation"
            raise CycleError(f"create_http_{response.status_code}", response.text[:300])
        session = (response.json() or {}).get("data") or {}
        conversation_id = str(session.get("conversationId") or "")
        if not conversation_id or not session.get("clientToken") or not session.get("serverUrl"):
            raise CycleError("create_invalid_response", response.text[:300])
        row["conversation_id"] = conversation_id
        row["session_id"] = conversation_id
        row["room_name"] = str(session.get("roomName") or "")
        await slog.log(f"Session created successfully conversation={conversation_id}")

        room = rtc.Room()
        response_tracker = ResponseTracker(config.speech_threshold_rms, config.response_silence_ms, capture=False)

        @room.on("track_subscribed")
        def _on_track(track: rtc.Track, publication: rtc.RemoteTrackPublication, participant: rtc.RemoteParticipant):
            if track.kind == rtc.TrackKind.KIND_AUDIO and response_tracker is not None:
                task = asyncio.create_task(consume_agent_track(track, response_tracker))
                audio_tasks.append(task)

        @room.on("data_received")
        def _on_data(packet):
            # optional: capture worker events if present; not required for pass/fail
            return

        @room.on("participant_disconnected")
        def _on_participant_left(participant: rtc.RemoteParticipant):
            if participant.identity.startswith("agent-"):
                agent_left.set()
                asyncio.create_task(slog.log(f"Agent left the room identity={participant.identity}"))

        connect_started = time.perf_counter()
        row["livekit_connection_timestamp"] = now_iso()
        try:
            await asyncio.wait_for(
                room.connect(str(session["serverUrl"]), str(session["clientToken"]), rtc.RoomOptions(auto_subscribe=True)),
                timeout=CONNECT_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            raise CycleError("connect_timeout", f"LiveKit join exceeded {CONNECT_TIMEOUT_S}s")
        except Exception as exc:
            raise CycleError("livekit_connect_failed", str(exc))
        row["livekit_connection_duration_ms"] = elapsed_ms(connect_started)
        row["connect_ms"] = row["livekit_connection_duration_ms"]
        await slog.log("Connected to LiveKit")

        # The call clock starts after the LiveKit connection, per call_end_after_seconds.
        call_started = time.perf_counter()
        row["call_start_timestamp"] = now_iso()
        deadline = call_started + config.call_duration_seconds if config.call_duration_seconds else None

        join_budget = config.intro_timeout_seconds
        if deadline:
            join_budget = max(1.0, min(join_budget, deadline - time.perf_counter()))
        state, joined_ms = await wait_for_agent(room, join_budget, connect_started)
        row["agent_state"] = state
        row["agent_joined_ms"] = joined_ms
        row["listen_ms"] = elapsed_ms(connect_started)
        row["agent_ready_ms"] = max(0, row["listen_ms"] - (row["livekit_connection_duration_ms"] or 0))
        row["agent_join_timestamp"] = now_iso()
        row["agent_join_duration_ms"] = joined_ms
        await slog.log(f"Agent ready state={state} join_ms={joined_ms} ready_ms={row['agent_ready_ms']}")

        # publish audio
        publisher = AudioPublisher(room)
        try:
            await asyncio.wait_for(publisher.start(), timeout=CONNECT_TIMEOUT_S)
            row["user_audio_publishing_status"] = "ok"
            await slog.log("User audio publisher started")
        except asyncio.TimeoutError:
            row["user_audio_publishing_status"] = "failed"
            raise CycleError("audio_publish_timeout", f"track publication exceeded {CONNECT_TIMEOUT_S}s")
        except Exception as exc:
            row["user_audio_publishing_status"] = "failed"
            raise CycleError("audio_publish_failed", str(exc))

        # Let the greeting/intro finish before sending the first message; never talk over the agent.
        intro_budget = config.intro_timeout_seconds
        if deadline:
            intro_budget = max(1.0, min(intro_budget, deadline - time.perf_counter()))
        await response_tracker.wait_first_speech(min(5.0, intro_budget))
        if not await response_tracker.wait_quiet(intro_budget):
            raise CycleError("agent_intro_not_settled", "agent was still speaking when the call deadline or intro timeout was reached")
        row["ai_audio_receiving_status"] = "receiving" if response_tracker.received_audio_ms > 0 else "no_audio"

        end_reason = ""
        for turn in range(1, config.conversation_turns + 1):
            if deadline and time.perf_counter() >= deadline:
                end_reason = "call_duration_reached"
                break
            clip = audio_bank.pick(session_index - 1, turn - 1, config.message_selection)
            msg_text = clip.label or clip.path.name

            quiet_budget = config.turn_timeout_seconds
            if deadline:
                quiet_budget = min(quiet_budget, max(0.0, deadline - time.perf_counter()))
            if quiet_budget <= 0 or not await response_tracker.wait_quiet(quiet_budget):
                end_reason = "agent_did_not_settle"
                set_error("conversation", "agent_did_not_settle", f"turn {turn}: agent still speaking before next message")
                await slog.log("Not sending next message: agent still speaking", turn=turn)
                break

            if deadline and deadline - time.perf_counter() < clip.duration_ms / 1000 + MIN_TURN_RESPONSE_WINDOW_S:
                end_reason = "insufficient_call_time"
                break

            row["conversation_turns_attempted"] += 1
            turn_record: dict[str, Any] = {
                "turn_number": turn,
                "user_message": _redact_text(msg_text),
                "audio_file": str(clip.path),
                "message_timestamp": now_iso(),
                "ai_response_received": False,
                "response_timestamp": None,
                "response_latency_ms": None,
                "validation_status": "fail",
                "error": "",
                "speech_ms": 0,
                "response_duration_ms": 0,
            }
            await slog.log(f"User message published: {msg_text[:80]}", turn=turn)
            try:
                response_tracker.drain()
                speak_started = time.perf_counter()
                await asyncio.wait_for(publisher.speak(clip.samples, realtime=True), timeout=clip.duration_ms / 1000 + 30)
                speech_ended = time.perf_counter()
                # allow agent to respond; bound by turn timeout and call deadline
                remaining_turn = config.turn_timeout_seconds
                if deadline:
                    remaining_turn = min(remaining_turn, max(0.0, deadline - time.perf_counter()))
                turn_result, agent_gone = await wait_turn_or_agent_exit(
                    response_tracker, speak_started, speech_ended, remaining_turn, agent_left)
                if agent_gone:
                    turn_record["error"] = "agent_left"
                    row["conversation_turns_failed"] += 1
                    set_error("agent_join", "agent_left", "agent disconnected before answering")
                    end_reason = "agent_left"
                    await slog.log("Agent left the room before answering", turn=turn)
                elif turn_result.completed and turn_result.first_audio_ms is not None:
                    turn_record["ai_response_received"] = True
                    turn_record["response_timestamp"] = now_iso()
                    turn_record["response_latency_ms"] = turn_result.first_audio_ms
                    turn_record["validation_status"] = "pass"
                    turn_record["speech_ms"] = turn_result.speech_ms
                    turn_record["response_duration_ms"] = turn_result.duration_ms
                    row["conversation_turns_successful"] += 1
                    row["ai_response_latencies_ms"].append(turn_result.first_audio_ms)
                    await slog.log(f"AI response received latency={turn_result.first_audio_ms}ms", turn=turn)
                else:
                    err = "no_ai_response" if turn_result.first_audio_ms is None else "ai_response_incomplete"
                    turn_record["error"] = err
                    turn_record["speech_ms"] = turn_result.speech_ms
                    turn_record["response_duration_ms"] = turn_result.duration_ms
                    turn_record["waited_ms"] = round((time.perf_counter() - speech_ended) * 1000)
                    row["conversation_turns_failed"] += 1
                    end_reason = "turn_failed"
                    await slog.log(
                        f"AI response validation failed: {err} after {turn_record['waited_ms'] / 1000:.1f}s "
                        f"(agent ready {row['agent_ready_ms'] / 1000:.1f}s after connect, "
                        f"call cap {config.call_duration_seconds or 'none'}s)",
                        turn=turn,
                    )
            except Exception as exc:
                turn_record["error"] = f"turn_error:{type(exc).__name__}"
                row["conversation_turns_failed"] += 1
                end_reason = "turn_error"
                await slog.log(f"Turn failed: {exc}", turn=turn)
            row["conversation_turns"].append(turn_record)

            # Stop the conversation after a failed turn instead of sending the next message anyway.
            if end_reason:
                break

        # auto terminate / natural end
        if end_reason:
            row["disconnection_reason"] = end_reason
        elif deadline:
            remaining = deadline - time.perf_counter()
            if remaining > 0:
                await publisher.silence(int(min(remaining, 1.0) * 1000), realtime=True)
                remaining = deadline - time.perf_counter()
                if remaining > 0:
                    await asyncio.sleep(remaining)
            row["disconnection_reason"] = "auto_terminated_after_configured_duration"
        else:
            row["disconnection_reason"] = row["disconnection_reason"] or "completed"

        row["ai_audio_receiving_status"] = "ok" if response_tracker.received_audio_ms > 0 else "no_audio"
        row["call_end_timestamp"] = now_iso()
        row["actual_call_duration_ms"] = elapsed_ms(call_started)

        # explicit end
        end_started = time.perf_counter()
        try:
            end_resp = await authed_request(client, config, lease, "POST", f"{config.workspace_url}{CREATE_PATH}/{conversation_id}/end", space_id=agent.get("space_id"))
            row["end_status"] = end_resp.status_code
            row["end_ms"] = elapsed_ms(end_started)
            end_done = end_resp.status_code == 200
            if not end_done:
                set_error("session_end", f"end_http_{end_resp.status_code}", end_resp.text[:300])
        except Exception as exc:
            row["end_ms"] = elapsed_ms(end_started)
            set_error("session_end", "end_error", str(exc))

        turns_ok = row["conversation_turns_successful"]
        turns_attempted = row["conversation_turns_attempted"]
        conversation_ok = (
            turns_attempted >= config.conversation_turns
            and turns_ok == turns_attempted
            and row["conversation_turns_failed"] == 0
        )
        if row["error"]:
            pass
        elif not conversation_ok:
            detail = f"{turns_ok}/{config.conversation_turns} turns passed (attempted {turns_attempted})"
            if row.get("agent_ready_ms") is not None:
                detail += f"; agent ready {row['agent_ready_ms'] / 1000:.1f}s after connect"
            set_error("conversation", "conversation_validation_failed", detail)
        elif not end_done:
            pass
        else:
            row["result"] = "ok"
            row["session_completion_status"] = "completed"
            await slog.log("Session completed successfully")

    except CycleError as exc:
        row["error"] = exc.code
        row["error_detail"] = exc.detail
        row["error_details"] = exc.detail
        row["session_completion_status"] = "failed"
        if not row["error_category"]:
            code = exc.code
            if code.startswith("create_http_401") or code.startswith("login_"):
                row["error_category"] = "authentication"
            elif code.startswith("create_"):
                row["error_category"] = "session_creation"
            elif code.startswith("connect") or code.startswith("livekit"):
                row["error_category"] = "livekit_connection"
            elif "agent" in code or "listen" in code:
                row["error_category"] = "agent_join"
            elif "audio_publish" in code:
                row["error_category"] = "audio_publishing"
            elif "audio_receive" in code or "no_ai_response" in code:
                row["error_category"] = "audio_receiving"
            elif code.startswith("end_"):
                row["error_category"] = "session_end"
            else:
                row["error_category"] = "unknown"
        await slog.log(f"Session failed: {exc.code} {exc.detail}")
    except asyncio.TimeoutError:
        row["error"] = "cycle_timeout"
        row["error_category"] = "timeout"
        row["session_completion_status"] = "failed"
        await slog.log("Session failed: cycle_timeout")
    except Exception as exc:
        row["error"] = "unexpected_error"
        row["error_detail"] = f"{type(exc).__name__}: {exc}"
        row["error_details"] = row["error_detail"]
        row["error_category"] = "unexpected"
        row["session_completion_status"] = "failed"
        await slog.log(f"Session failed: {type(exc).__name__}: {exc}")
    finally:
        row["call_end_timestamp"] = row["call_end_timestamp"] or now_iso()
        if row["actual_call_duration_ms"] is None and row["call_start_timestamp"]:
            try:
                start_dt = datetime.fromisoformat(row["call_start_timestamp"])
                end_dt = datetime.fromisoformat(row["call_end_timestamp"])
                row["actual_call_duration_ms"] = int((end_dt - start_dt).total_seconds() * 1000)
            except Exception:
                pass
        row["total_ms"] = elapsed_ms(started)
        if response_tracker is not None:
            row["received_audio_ms"] = response_tracker.received_audio_ms
            row["ai_speech_ms"] = response_tracker.speech_ms
            if row["ai_audio_receiving_status"] in ("not_started", "receiving") and response_tracker.received_audio_ms > 0:
                row["ai_audio_receiving_status"] = "ok"
            elif row["ai_audio_receiving_status"] == "not_started":
                row["ai_audio_receiving_status"] = "no_audio"
        else:
            row["received_audio_ms"] = 0
            row["ai_speech_ms"] = 0
        for t in audio_tasks:
            t.cancel()
        if audio_tasks:
            await asyncio.gather(*audio_tasks, return_exceptions=True)
        if publisher is not None:
            await publisher.close()
        if room is not None:
            await disconnect_room(room)
        if conversation_id and not end_done:
            try:
                end_resp = await authed_request(client, config, lease, "POST", f"{config.workspace_url}{CREATE_PATH}/{conversation_id}/end", space_id=agent.get("space_id"))
                row["end_status"] = end_resp.status_code
                row["fallback_end_status"] = end_resp.status_code
                end_done = end_resp.status_code == 200
            except Exception as exc:
                row["error_detail"] = (f"{row.get('error_detail','')} | fallback end: {exc}").strip(" |")
                row["error_details"] = row["error_detail"]
        if not row["disconnection_reason"]:
            row["disconnection_reason"] = "error" if row["result"] != "ok" else "completed"
        if active_changed:
            await tracker_active.change(-1, f"end:{vu}")
        await slog.log(f"Session finalized status={row['session_completion_status']} reason={row.get('disconnection_reason','')}")
        row["session_log_file"] = str(session_log_path)
        row["session_log_lines"] = slog.lines
    return row


# ---------- reporting ----------

def percentile(sorted_values: list[float], value: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    pos = (len(sorted_values) - 1) * value / 100
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(sorted_values[lo])
    return float(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo))


def latency_stats(values: list[int | float | None]) -> dict:
    clean = sorted(float(v) for v in values if v is not None)
    if not clean:
        return {}
    return {
        "count": len(clean),
        "min": round(min(clean)),
        "p50": round(percentile(clean, 50)),
        "p95": round(percentile(clean, 95)),
        "p99": round(percentile(clean, 99)),
        "max": round(max(clean)),
        "mean": round(statistics.fmean(clean)),
    }


def _safe_rate(num: int, den: int) -> float:
    return round((num / den) * 100, 2) if den else 0.0


def summarize(config: RunConfig, agents: list[dict], records: list[dict], active_tracker: ActiveTracker, run_id: str, started_at: str, finished_at: str) -> dict:
    failed = [r for r in records if r.get("result") != "ok"]
    ok = [r for r in records if r.get("result") == "ok"]
    leaked = [r for r in records if r.get("conversation_id") and r.get("end_status") != 200 and r.get("fallback_end_status") != 200]

    all_turns = [t for r in records for t in r.get("conversation_turns", [])]
    turn_ok = [t for t in all_turns if t.get("validation_status") == "pass"]
    turn_fail = [t for t in all_turns if t.get("validation_status") != "pass"]
    missing_ai = [t for t in all_turns if not t.get("ai_response_received")]
    incomplete_sessions = [r for r in records if r.get("conversation_turns_attempted", 0) > 0 and r.get("conversation_turns_failed", 0) > 0]

    # failure categories
    failure_groups: dict[str, list[dict[str, Any]]] = {}
    for r in failed:
        cat = r.get("error_category") or "unknown"
        failure_groups.setdefault(cat, []).append({
            "session_id": r.get("session_id"),
            "virtual_user": r.get("virtual_user_number"),
            "agent_id": r.get("agent_id"),
            "error": r.get("error"),
            "detail": r.get("error_details") or r.get("error_detail"),
        })

    # concurrency over time from timeline
    timeline = active_tracker.timeline

    # per-agent
    per_agent = {}
    for agent in agents:
        aid = str(agent.get("agent_id") or agent.get("flow_version_id"))
        rows = [r for r in records if str(r.get("agent_id")) == aid]
        per_agent[aid] = {
            "name": agent.get("name"),
            "mode": agent.get("mode"),
            "version": agent.get("version_number"),
            "attempted": len(rows),
            "ok": sum(1 for r in rows if r.get("result") == "ok"),
            "failed": sum(1 for r in rows if r.get("result") != "ok"),
        }

    total = len(records)
    summary = {
        "test_run_id": run_id,
        "test_scenario": "duration" if config.test_duration_seconds else "iterations",
        "test_start_time": started_at,
        "test_end_time": finished_at,
        "configured_concurrency": config.concurrency,
        "max_concurrency_limit": config.max_concurrency,
        "max_achieved_concurrency": active_tracker.peak,
        "total_sessions_attempted": total,
        "successful_sessions": len(ok),
        "failed_sessions": len(failed),
        "overall_success_rate": _safe_rate(len(ok), total),
        "leaked_sessions": len(leaked),
        "session_performance": {
            "avg_session_creation_ms": round(statistics.fmean([r["session_creation_duration_ms"] for r in records if r.get("session_creation_duration_ms") is not None])) if any(r.get("session_creation_duration_ms") is not None for r in records) else None,
            "avg_livekit_connection_ms": round(statistics.fmean([r["livekit_connection_duration_ms"] for r in records if r.get("livekit_connection_duration_ms") is not None])) if any(r.get("livekit_connection_duration_ms") is not None for r in records) else None,
            "avg_agent_join_ms": round(statistics.fmean([r["agent_join_duration_ms"] for r in records if r.get("agent_join_duration_ms") is not None])) if any(r.get("agent_join_duration_ms") is not None for r in records) else None,
            "avg_agent_ready_ms": round(statistics.fmean([r["agent_ready_ms"] for r in records if r.get("agent_ready_ms") is not None])) if any(r.get("agent_ready_ms") is not None for r in records) else None,
            "avg_call_duration_ms": round(statistics.fmean([r["actual_call_duration_ms"] for r in records if r.get("actual_call_duration_ms") is not None])) if any(r.get("actual_call_duration_ms") is not None for r in records) else None,
            "avg_ai_response_latency_ms": round(statistics.fmean([lat for r in records for lat in r.get("ai_response_latencies_ms", [])])) if any(r.get("ai_response_latencies_ms") for r in records) else None,
            "response_latency": latency_stats([lat for r in records for lat in r.get("ai_response_latencies_ms", [])]),
        },
        "conversation_analysis": {
            "total_conversation_turns": len(all_turns),
            "successful_conversation_turns": len(turn_ok),
            "failed_conversation_turns": len(turn_fail),
            "average_response_latency_per_turn_ms": round(statistics.fmean([t["response_latency_ms"] for t in turn_ok if t.get("response_latency_ms") is not None])) if any(t.get("response_latency_ms") is not None for t in turn_ok) else None,
            "missing_ai_responses": len(missing_ai),
            "sessions_with_incomplete_conversations": len(incomplete_sessions),
            "conversation_validation_success_rate": _safe_rate(len(turn_ok), len(all_turns)),
        },
        "failure_analysis": {
            "by_category": {k: len(v) for k, v in sorted(failure_groups.items())},
            "details": failure_groups,
            "error_counts": dict(sorted(Counter(r.get("error") for r in failed).items())),
        },
        "concurrency_analysis": {
            "max_active_sessions": active_tracker.peak,
            "timeline": timeline,
        },
        "per_agent": per_agent,
        "latency_ms": {
            "create": latency_stats([r.get("session_creation_duration_ms") for r in records]),
            "connect": latency_stats([r.get("livekit_connection_duration_ms") for r in records]),
            "agent_join": latency_stats([r.get("agent_join_duration_ms") for r in records]),
            "agent_ready": latency_stats([r.get("agent_ready_ms") for r in records]),
            "ai_response": latency_stats([lat for r in records for lat in r.get("ai_response_latencies_ms", [])]),
            "total": latency_stats([r.get("total_ms") for r in records]),
        },
    }
    return summary


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    return obj


def write_json_report(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(_json_safe(payload), indent=2, ensure_ascii=False), encoding="utf-8")


def write_csv_report(path: Path, records: list[dict]) -> None:
    fields = [
        "test_run_id","session_id","agent_id","agent_name","user_id","virtual_user_number",
        "session_creation_timestamp","session_creation_duration_ms","livekit_connection_timestamp","livekit_connection_duration_ms",
        "agent_join_timestamp","agent_join_duration_ms","agent_ready_ms","call_start_timestamp","call_end_timestamp","actual_call_duration_ms","configured_call_timeout_seconds",
        "conversation_turns_attempted","conversation_turns_successful","conversation_turns_failed",
        "user_audio_publishing_status","ai_audio_receiving_status","session_completion_status","disconnection_reason","error_category","error_details",
        "result","error","create_status","end_status","fallback_end_status","total_ms","room_name","session_log_file"
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as h:
        w = csv.DictWriter(h, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in records:
            row = dict(r)
            row["ai_response_latencies_ms"] = ";".join(str(x) for x in r.get("ai_response_latencies_ms", []))
            w.writerow(row)


def write_turns_csv(path: Path, records: list[dict]) -> None:
    fields = ["test_run_id","session_id","agent_id","user_id","virtual_user_number","turn_number","user_message","message_timestamp","ai_response_received","response_timestamp","response_latency_ms","validation_status","error"]
    with path.open("w", newline="", encoding="utf-8-sig") as h:
        w = csv.DictWriter(h, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in records:
            for t in r.get("conversation_turns", []):
                row = {k: t.get(k) for k in fields}
                row.update({
                    "test_run_id": r.get("test_run_id"),
                    "session_id": r.get("session_id"),
                    "agent_id": r.get("agent_id"),
                    "user_id": r.get("user_id"),
                    "virtual_user_number": r.get("virtual_user_number"),
                })
                w.writerow(row)


def _html_escape(s: Any) -> str:
    return str(s if s is not None else "").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace('"',"&quot;")


def _seconds(value: Any) -> str:
    if value is None or value == "":
        return ""
    try:
        return f"{float(value) / 1000:.2f}"
    except (TypeError, ValueError):
        return _html_escape(value)


def _svg_polyline(points: list[tuple[float,float]], width: int, height: int, color: str, max_y: float | None = None) -> str:
    if not points:
        return ""
    max_x = max(p[0] for p in points) or 1.0
    max_y = max_y or (max(p[1] for p in points) or 1.0)
    pad = 30
    def sx(x): return pad + (x / max_x) * (width - pad - 10)
    def sy(y): return height - pad - (y / max_y) * (height - pad - 10)
    pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x,y in points)
    return f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="{width}" height="{height}" fill="#fff" stroke="#ddd"/><polyline fill="none" stroke="{color}" stroke-width="2" points="{pts}"/></svg>'


def _svg_bars(labels: list[str], values: list[float], width: int, height: int, color: str) -> str:
    if not values:
        return ""
    max_y = max(values) or 1.0
    pad = 30
    bar_w = max(10, (width - pad - 10) / max(1, len(values)) - 6)
    parts = [f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="{width}" height="{height}" fill="#fff" stroke="#ddd"/>']
    for i, (lab, val) in enumerate(zip(labels, values)):
        x = pad + i * (bar_w + 6)
        h = (val / max_y) * (height - pad - 20)
        y = height - pad - h
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{h:.1f}" fill="{color}"><title>{_html_escape(lab)}: {val:g}</title></rect>')
        parts.append(f'<text x="{x + bar_w/2:.1f}" y="{height-10}" font-size="10" text-anchor="middle">{_html_escape(lab[:10])}</text>')
    parts.append('</svg>')
    return "".join(parts)


def write_html_report(path: Path, config: RunConfig, agents: list[dict], records: list[dict], summary: dict) -> None:
    sp = summary.get("session_performance", {})
    rl = sp.get("response_latency", {})
    ca = summary.get("conversation_analysis", {})
    fa = summary.get("failure_analysis", {})
    conc = summary.get("concurrency_analysis", {})

    # charts
    timeline = conc.get("timeline", [])
    conc_points = [(float(t.get("t",0)), float(t.get("active",0))) for t in timeline]
    conc_svg = _svg_polyline(conc_points, 700, 220, "#2563eb", max_y=max([p[1] for p in conc_points] or [1]))

    # latency over sessions (seconds)
    resp_points = [(i+1, float(r.get("ai_response_latencies_ms",[0])[0]) / 1000) for i,r in enumerate(records) if r.get("ai_response_latencies_ms")]
    resp_svg = _svg_polyline(resp_points, 700, 220, "#16a34a")

    # create/connect/join bars (avg, seconds)
    stage_labels = ["Create","Connect","AgentReady","AIResp"]
    stage_vals = [sp.get("avg_session_creation_ms") or 0, sp.get("avg_livekit_connection_ms") or 0, sp.get("avg_agent_ready_ms") or 0, sp.get("avg_ai_response_latency_ms") or 0]
    stage_svg = _svg_bars(stage_labels, [float(v) / 1000 for v in stage_vals], 700, 220, "#7c3aed")

    # success/fail
    sf_svg = _svg_bars(["Success","Failed"], [summary.get("successful_sessions",0), summary.get("failed_sessions",0)], 350, 220, "#0891b2")

    # error distribution
    err_counts = fa.get("error_counts", {})
    err_svg = _svg_bars(list(err_counts.keys())[:12], [float(v) for v in list(err_counts.values())[:12]], 700, 220, "#dc2626") if err_counts else "<p>No failures</p>"

    # p50/p95/p99 (seconds)
    pct_svg = _svg_bars(["P50","P95","P99"], [float(rl.get("p50",0)) / 1000, float(rl.get("p95",0)) / 1000, float(rl.get("p99",0)) / 1000], 350, 220, "#ea580c")

    # session rows
    session_rows = []
    for r in records:
        turns_html = "<table class='inner'><tr><th>Turn</th><th>Message</th><th>Sent</th><th>AI</th><th>Resp ts</th><th>Latency (s)</th><th>Status</th><th>Error</th></tr>"
        for t in r.get("conversation_turns", []):
            turns_html += f"<tr><td>{t.get('turn_number')}</td><td>{_html_escape(t.get('user_message',''))}</td><td>{_html_escape(t.get('message_timestamp',''))}</td><td>{'yes' if t.get('ai_response_received') else 'no'}</td><td>{_html_escape(t.get('response_timestamp',''))}</td><td>{_seconds(t.get('response_latency_ms'))}</td><td>{_html_escape(t.get('validation_status',''))}</td><td>{_html_escape(t.get('error',''))}</td></tr>"
        turns_html += "</table>"
        session_rows.append(f"""
<tr class="session-row" data-result="{_html_escape(r.get('result'))}" data-agent="{_html_escape(r.get('agent_id'))}" data-user="{_html_escape(r.get('user_id'))}" data-session="{_html_escape(r.get('session_id'))}">
<td>{_html_escape(r.get('virtual_user_number'))}</td>
<td>{_html_escape(r.get('session_id'))}</td>
<td>{_html_escape(r.get('agent_id'))}</td>
<td>{_html_escape(r.get('user_id'))}</td>
<td>{_html_escape(r.get('result'))}</td>
<td>{_seconds(r.get('session_creation_duration_ms'))}</td>
<td>{_seconds(r.get('livekit_connection_duration_ms'))}</td>
<td>{_seconds(r.get('agent_ready_ms'))}</td>
<td>{_seconds(r.get('actual_call_duration_ms'))}</td>
<td>{_html_escape(r.get('conversation_turns_attempted'))}/{_html_escape(r.get('conversation_turns_successful'))}/{_html_escape(r.get('conversation_turns_failed'))}</td>
<td>{_html_escape(r.get('error_category'))}</td>
<td>{_html_escape(r.get('error_details') or r.get('error_detail'))}</td>
<td><details><summary>details</summary><div class='details'>{turns_html}<p><b>Disconnection:</b> {_html_escape(r.get('disconnection_reason'))}</p><p><b>Log:</b> {_html_escape(r.get('session_log_file'))}</p></div></details></td>
</tr>""")

    fail_rows = ""
    for cat, items in fa.get("details", {}).items():
        for it in items:
            fail_rows += f"<tr><td>{_html_escape(cat)}</td><td>{_html_escape(it.get('session_id'))}</td><td>{_html_escape(it.get('agent_id'))}</td><td>{_html_escape(it.get('error'))}</td><td>{_html_escape(it.get('detail'))}</td></tr>"

    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Voice Agent Stress Report { _html_escape(summary.get('test_run_id')) }</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#111;background:#f6f7fb}}
h1,h2{{color:#1f2937}} .card{{background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:16px;margin:16px 0}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{border:1px solid #e5e7eb;padding:6px 8px;vertical-align:top}} th{{background:#f3f4f6;position:sticky;top:0}}
.inner th,.inner td{{font-size:12px}} .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}}
.kpi{{font-size:24px;font-weight:700}} .muted{{color:#6b7280}} .controls input,.controls select{{margin-right:8px;padding:6px}}
.details{{max-width:900px;overflow:auto}} .ok{{color:#16a34a}} .bad{{color:#dc2626}}
</style></head><body>
<h1>Voice Agent Stress Report</h1>
<div class="card"><h2>A. Test Summary</h2>
<div class="grid">
<div><div class="muted">Test Run ID</div><div class="kpi">{_html_escape(summary.get('test_run_id'))}</div></div>
<div><div class="muted">Scenario</div><div class="kpi">{_html_escape(summary.get('test_scenario'))}</div></div>
<div><div class="muted">Success Rate</div><div class="kpi">{_html_escape(summary.get('overall_success_rate'))}%</div></div>
<div><div class="muted">Sessions</div><div class="kpi">{summary.get('successful_sessions')}/{summary.get('total_sessions_attempted')}</div></div>
</div>
<table><tr><th>Start</th><th>End</th><th>Configured concurrency</th><th>Max achieved</th><th>Total</th><th>Success</th><th>Failed</th></tr>
<tr><td>{_html_escape(summary.get('test_start_time'))}</td><td>{_html_escape(summary.get('test_end_time'))}</td><td>{_html_escape(summary.get('configured_concurrency'))}</td><td>{_html_escape(summary.get('max_achieved_concurrency'))}</td><td>{_html_escape(summary.get('total_sessions_attempted'))}</td><td>{_html_escape(summary.get('successful_sessions'))}</td><td>{_html_escape(summary.get('failed_sessions'))}</td></tr></table></div>

<div class="card"><h2>B. Session Performance (seconds)</h2>
<table><tr><th>Avg create</th><th>Avg connect</th><th>Avg agent ready</th><th>Avg call duration</th><th>Avg AI response</th><th>P50</th><th>P95</th><th>P99</th><th>Min</th><th>Max</th></tr>
<tr><td>{_seconds(sp.get('avg_session_creation_ms'))}</td><td>{_seconds(sp.get('avg_livekit_connection_ms'))}</td><td>{_seconds(sp.get('avg_agent_ready_ms'))}</td><td>{_seconds(sp.get('avg_call_duration_ms'))}</td><td>{_seconds(sp.get('avg_ai_response_latency_ms'))}</td><td>{_seconds(rl.get('p50'))}</td><td>{_seconds(rl.get('p95'))}</td><td>{_seconds(rl.get('p99'))}</td><td>{_seconds(rl.get('min'))}</td><td>{_seconds(rl.get('max'))}</td></tr></table></div>

<div class="card"><h2>C. Conversation Analysis</h2>
<table><tr><th>Total turns</th><th>Successful turns</th><th>Failed turns</th><th>Avg response latency/turn (s)</th><th>Missing AI responses</th><th>Sessions w/ incomplete conversations</th><th>Validation success rate</th></tr>
<tr><td>{_html_escape(ca.get('total_conversation_turns'))}</td><td>{_html_escape(ca.get('successful_conversation_turns'))}</td><td>{_html_escape(ca.get('failed_conversation_turns'))}</td><td>{_seconds(ca.get('average_response_latency_per_turn_ms'))}</td><td>{_html_escape(ca.get('missing_ai_responses'))}</td><td>{_html_escape(ca.get('sessions_with_incomplete_conversations'))}</td><td>{_html_escape(ca.get('conversation_validation_success_rate'))}%</td></tr></table></div>

<div class="card"><h2>D. Failure Analysis</h2>
<p><b>By category:</b> {_html_escape(json.dumps(fa.get('by_category', {}), ensure_ascii=False))}</p>
<table><tr><th>Category</th><th>Session</th><th>Agent</th><th>Error</th><th>Detail</th></tr>{fail_rows or '<tr><td colspan="5">No failures</td></tr>'}</table></div>

<div class="card"><h2>E. Concurrency Analysis</h2>
<p>Max concurrent active sessions: <b>{_html_escape(conc.get('max_active_sessions'))}</b></p>
{conc_svg}</div>

<div class="card"><h2>F. Per-Session Details</h2>
<div class="controls">
<input id="q" placeholder="Search session ID" oninput="filterRows()">
<select id="result" onchange="filterRows()"><option value="">All results</option><option value="ok">Successful</option><option value="failed">Failed</option></select>
<select id="agent" onchange="filterRows()"><option value="">All agents</option>{''.join(f'<option value="{_html_escape(a.get("agent_id"))}">{_html_escape(a.get("name"))} ({_html_escape(a.get("agent_id"))})</option>' for a in agents)}</select>
<input id="user" placeholder="Filter user ID" oninput="filterRows()">
</div>
<table id="sessions"><thead><tr><th>VU</th><th>Session ID</th><th>Agent</th><th>User</th><th>Result</th><th>Create (s)</th><th>Connect (s)</th><th>Agent ready (s)</th><th>Call (s)</th><th>Turns A/S/F</th><th>Error category</th><th>Error</th><th>Details</th></tr></thead><tbody>{''.join(session_rows)}</tbody></table></div>

<div class="card"><h2>G. Performance Charts</h2>
<div class="grid">
<div><h3>Concurrent sessions over time</h3>{conc_svg}</div>
<div><h3>AI response latency over sessions (s)</h3>{resp_svg or '<p>No response latency data</p>'}</div>
<div><h3>Avg stage latency (s)</h3>{stage_svg}</div>
<div><h3>Success vs Failed</h3>{sf_svg}</div>
<div><h3>P50/P95/P99 latency (s)</h3>{pct_svg}</div>
<div><h3>Error distribution</h3>{err_svg}</div>
</div></div>

<script>
function filterRows() {{
  const q = document.getElementById('q').value.toLowerCase();
  const r = document.getElementById('result').value;
  const a = document.getElementById('agent').value;
  const u = document.getElementById('user').value.toLowerCase();
  document.querySelectorAll('.session-row').forEach(tr => {{
    const ok = (!q || tr.dataset.session.toLowerCase().includes(q))
      && (!r || tr.dataset.result === r)
      && (!a || tr.dataset.agent === a)
      && (!u || tr.dataset.user.toLowerCase().includes(u));
    tr.style.display = ok ? '' : 'none';
  }});
}}
</script>
</body></html>"""
    path.write_text(html, encoding="utf-8")


def write_reports(config: RunConfig, agents: list[dict], records: list[dict], active_tracker: ActiveTracker, run_id: str, started_at: str, finished_at: str) -> dict:
    config.report_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize(config, agents, records, active_tracker, run_id, started_at, finished_at)
    payload = {
        "summary": summary,
        "config": {
            "base_url": config.target,
            "workspace_url": config.workspace_url,
            "accounts_url": config.accounts_url,
            "concurrency": config.concurrency,
            "max_concurrency": config.max_concurrency,
            "ramp_up_seconds": config.ramp_up_seconds,
            "test_duration_seconds": config.test_duration_seconds,
            "call_duration_seconds": config.call_duration_seconds,
            "conversation_turns": config.conversation_turns,
            "message_selection": config.message_selection,
            "agents": agents,
        },
        "records": records,
    }
    write_json_report(config.report_dir / "report.json", payload)
    write_csv_report(config.report_dir / "report.csv", records)
    write_turns_csv(config.report_dir / "conversation_turns.csv", records)
    write_html_report(config.report_dir / "report.html", config, agents, records, summary)
    # simple markdown summary
    md = [f"# Voice Agent Stress Report", "", f"- Run ID: {run_id}", f"- Start: {started_at}", f"- End: {finished_at}", f"- Sessions: {summary['successful_sessions']}/{summary['total_sessions_attempted']} ok ({summary['overall_success_rate']}%)", f"- Max active: {summary['max_achieved_concurrency']}", f"- Turns: {summary['conversation_analysis']['successful_conversation_turns']}/{summary['conversation_analysis']['total_conversation_turns']} passed", "", "See report.html, report.json, report.csv, conversation_turns.csv"]
    (config.report_dir / "report.md").write_text("\n".join(md), encoding="utf-8")
    return summary


# ---------- orchestration / CLI ----------

class JsonlWriter:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._h = path.open("a", encoding="utf-8")
        self._lock = asyncio.Lock()

    async def write(self, row: dict) -> None:
        async with self._lock:
            self._h.write(json.dumps(_json_safe(row), ensure_ascii=False) + "\n")
            self._h.flush()

    def close(self) -> None:
        try:
            self._h.close()
        except Exception:
            pass


async def run(config: RunConfig) -> int:
    config.report_dir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    started_at = now_iso()
    writer = JsonlWriter(config.report_dir / "results.jsonl")
    records: list[dict] = []
    agents: list[dict] = []
    active_tracker = ActiveTracker()

    limits = httpx.Limits(max_connections=max(64, config.concurrency + 8), max_keepalive_connections=32)
    client = httpx.AsyncClient(verify=config.verify_tls, limits=limits)
    completed = False
    try:
        if not config.verify_tls:
            print("TLS verification is off for this target.", flush=True)
        audio_bank = AudioBank(config)
        print(f"audio clips: {len(audio_bank.clips)}", flush=True)
        for lease in config.leases:
            if lease.can_refresh:
                try:
                    await login(client, config.accounts_url, lease)
                except CycleError as exc:
                    hint = ""
                    if "Maximum allowed active session limit exhausted" in exc.detail:
                        hint = " (free a login slot: log off other devices/browsers in My Account, or add a fresh tokens entry to the config)"
                    raise SystemExit(f"{lease.label} login failed: {exc.code} {exc.detail}{hint}")
                print(f"logged in {lease.label}", flush=True)
            else:
                print(f"using {lease.label}", flush=True)

        try:
            agents = await resolve_agents(client, config, config.leases[0])
        except CycleError as exc:
            raise SystemExit(f"agent resolution failed: {exc.code} {exc.detail}")
        print("resolved agents:", flush=True)
        for a in agents:
            print(f"  {a.get('name')} -> {a.get('flow_version_id')} (v{a.get('version_number')}, {a.get('mode')}, {a.get('space_id') or 'central'})", flush=True)

        if config.call_duration_seconds and config.conversation_turns > 1:
            avg_clip_s = statistics.fmean(c.duration_ms for c in audio_bank.clips) / 1000
            min_call_s = INTRO_ALLOWANCE_S + config.conversation_turns * (avg_clip_s + RESPONSE_ALLOWANCE_S)
            if config.call_duration_seconds < min_call_s:
                print(
                    f"warning: call_end_after_seconds={config.call_duration_seconds:g} is short for "
                    f"{config.conversation_turns} turns (estimate >= {math.ceil(min_call_s)}s); "
                    "later turns may be skipped or cut off",
                    file=sys.stderr, flush=True,
                )

        sem = asyncio.Semaphore(config.concurrency)
        lease_lock = asyncio.Lock()
        lease_idx = 0

        async def next_lease() -> Lease:
            nonlocal lease_idx
            async with lease_lock:
                lease = config.leases[lease_idx % len(config.leases)]
                lease_idx += 1
                return lease

        tasks: list[asyncio.Task] = []
        session_counter = 0
        stop_at = time.perf_counter() + config.test_duration_seconds if config.test_duration_seconds else None
        ramp = max(0.0, config.ramp_up_seconds)
        total_planned = len(agents) * config.iterations * config.concurrency if not config.test_duration_seconds else None

        async def launch_one(agent: dict, idx: int):
            async with sem:
                lease = await next_lease()
                try:
                    row = await run_session(client, config, lease, agent, idx, audio_bank, active_tracker, run_id)
                except Exception as exc:
                    row = {
                        "test_run_id": run_id, "session_id": None, "agent_id": agent.get("agent_id"), "agent_name": agent.get("name"),
                        "user_id": f"VU-{idx}", "virtual_user_number": idx, "user_email": lease.email, "lease": lease.label,
                        "started_at": now_iso(), "finished_at": now_iso(), "result": "failed",
                        "conversation_turns_attempted": 0, "conversation_turns_successful": 0, "turns": [],
                        "error_category": "unexpected", "error": f"{type(exc).__name__}: {exc}", "error_detail": str(exc),
                    }
                await writer.write(row)
                records.append(row)
                status = row.get("result")
                turns = f"{row.get('conversation_turns_successful', 0)}/{row.get('conversation_turns_attempted', 0)}"
                lat = ""
                if row.get("ai_response_latencies_ms"):
                    lat = f" resp_first={row['ai_response_latencies_ms'][0]}ms"
                err = f" error={row.get('error')}" if row.get("error") else ""
                print(f"[{idx:03d}] {row.get('agent_name')} {status} turns={turns}{lat}{err}", flush=True)

        async def schedule():
            nonlocal session_counter
            if config.test_duration_seconds:
                # duration mode: keep launching while time remains
                i = 0
                while time.perf_counter() < stop_at:
                    for agent in agents:
                        # never queue more sessions than concurrency can run
                        while len([x for x in tasks if not x.done()]) >= config.concurrency:
                            if time.perf_counter() >= stop_at:
                                break
                            await asyncio.sleep(0.05)
                        if time.perf_counter() >= stop_at:
                            break
                        session_counter += 1
                        i += 1
                        # ramp-up spacing across concurrency
                        if ramp > 0 and i > 1:
                            delay = ramp / max(1, config.concurrency)
                            await asyncio.sleep(min(delay, max(0.0, stop_at - time.perf_counter())))
                        t = asyncio.create_task(launch_one(agent, session_counter))
                        tasks.append(t)
                if tasks:
                    await asyncio.gather(*tasks, return_exceptions=True)
                return

            # iteration/wave mode
            seq = 0
            for iteration in range(1, config.iterations + 1):
                for agent in agents:
                    for _ in range(config.concurrency):
                        seq += 1
                        session_counter = seq
                        if ramp > 0 and seq > 1:
                            await asyncio.sleep(ramp / max(1, total_planned - 1))
                        t = asyncio.create_task(launch_one(agent, seq))
                        tasks.append(t)
                        # throttle to concurrency
                        while len([x for x in tasks if not x.done()]) >= config.concurrency:
                            await asyncio.sleep(0.05)
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

        print(f"starting run {run_id} target={config.target} concurrency={config.concurrency}", flush=True)
        await schedule()
        completed = True

    finally:
        # Free the login session this run created, or repeated runs exhaust the account's session limit.
        for lease in config.leases:
            if lease.can_refresh and lease.token:
                try:
                    await client.put(
                        f"{config.accounts_url}/me/logoff",
                        headers={"Authorization": f"Bearer {lease.token}"},
                        timeout=5,
                    )
                except Exception:
                    pass
        try:
            await client.aclose()
        except Exception:
            pass
        writer.close()
        finished_at = now_iso()
        if records:
            summary = write_reports(config, agents, records, active_tracker, run_id, started_at, finished_at)
            print(f"done: {summary['successful_sessions']}/{summary['total_sessions_attempted']} ok, {summary['failed_sessions']} failed, leaked={summary.get('leaked_sessions',0)}", flush=True)
            print(f"report: {config.report_dir / 'report.html'}", flush=True)
            print(f"json:   {config.report_dir / 'report.json'}", flush=True)
        elif completed:
            print("no sessions completed; nothing to report", flush=True)
    if not records:
        return 2
    return 0 if summary['failed_sessions'] == 0 else 1


def print_plan(config: RunConfig) -> None:
    planned = "duration-driven" if config.test_duration_seconds else len(config.agent_specs) * config.iterations * config.concurrency
    print(f"target:      {config.target}")
    print(f"workspace:   {config.workspace_url}")
    print(f"accounts:    {config.accounts_url}")
    print(f"agents:      {', '.join(config.agent_names)}")
    print(f"concurrency: {config.concurrency}")
    print(f"ramp_up_s:   {config.ramp_up_seconds}")
    print(f"duration_s:  {config.test_duration_seconds}")
    print(f"call_timeout:{config.call_duration_seconds}")
    print(f"turns:       {config.conversation_turns} ({config.message_selection})")
    print(f"messages:    {len(config.messages)} configured")
    print(f"audio_dir:   {config.audio_dir}")
    print(f"planned:     {planned}")
    print(f"credentials: {', '.join(l.label for l in config.leases)}")
    print(f"reports:     {config.report_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Stress-test voice agent calls through the Workspace API.")
    parser.add_argument("--config", required=True, help="JSON config file")
    parser.add_argument("--iterations", type=int, help="waves per agent (iteration mode)")
    parser.add_argument("--concurrency", type=int, help="simultaneous sessions")
    parser.add_argument("--ramp-up-seconds", type=float, help="ramp-up window")
    parser.add_argument("--test-duration-seconds", type=float, help="duration mode")
    parser.add_argument("--call-duration-seconds", "--call-end-after-seconds", dest="call_duration_seconds", type=float, help="auto-terminate each call N seconds after LiveKit connect")
    parser.add_argument("--conversation-turns", type=int, help="turns per session")
    parser.add_argument("--message-selection", choices=["sequential", "random"], help="message selection")
    parser.add_argument("--base-url", help="override base URL")
    parser.add_argument("--report-dir", help="output directory")
    parser.add_argument("--max-concurrency", type=int, help="safety max concurrency")
    parser.add_argument("--dry-run", action="store_true", help="validate and print plan")
    args = parser.parse_args()

    try:
        raw = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        print(f"cannot read config: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"invalid config JSON: {exc}", file=sys.stderr)
        return 2

    overrides = {
        "base_url": args.base_url,
        "concurrency": args.concurrency,
        "report_dir": args.report_dir,
        "ramp_up_seconds": args.ramp_up_seconds,
        "test_duration_seconds": args.test_duration_seconds,
        "call_duration_seconds": args.call_duration_seconds,
        "conversation_turns": args.conversation_turns,
        "max_concurrency": args.max_concurrency,
        "config_path": args.config,
    }
    # message selection override
    if args.message_selection:
        raw = dict(raw)
        raw["message_selection"] = args.message_selection

    config = build_config(raw, args.iterations, overrides)
    print_plan(config)
    if args.dry_run:
        audio_bank = AudioBank(config)
        print(f"audio clips: {len(audio_bank.clips)}")
        return 0
    if config.concurrency > len(config.leases) * BACKEND_DEFAULT_VOICE_SESSIONS_PER_USER:
        print(
            f"warning: {config.concurrency} concurrent calls on {len(config.leases)} user(s); backend default is "
            f"{BACKEND_DEFAULT_VOICE_SESSIONS_PER_USER} voice sessions/user, so extra calls return 429 unless "
            "MAX_ACTIVE_VOICE_SESSIONS_PER_USER is raised on the target",
            flush=True,
        )
    try:
        return asyncio.run(run(config))
    except KeyboardInterrupt:
        print(f"interrupted; partial data in {config.report_dir / 'results.jsonl'}", file=sys.stderr)
        return 130
    except SystemExit:
        raise
    except Exception as exc:
        print(f"run failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
