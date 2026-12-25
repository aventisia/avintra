"""Transcribe caller and human speech while a human owns the call.

The transcriber subscribes directly to the caller and human LiveKit tracks and
runs one independent STT stream per speaker, so it never touches the passive
agent session and overlapping speech keeps its attribution. It never raises
into the call: a missing or failing STT simply leaves the recording intact.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.logger import logger
from livekit import rtc
from livekit.agents import stt
from livekit.agents.vad import VAD, VADEventType

HUMAN_IDENTITY_PREFIX = "human"
SPEAKER_CALLER = "caller"
SPEAKER_HUMAN = "human"
MIN_SPEAKING_WINDOW_SECONDS = 1.0
SPEAKING_RATE_CHARS_PER_SECOND = 15.0
STOP_SILENCE_FRAMES = 45
STOP_FLUSH_TIMEOUT_SECONDS = 4.5
READ_SAMPLE_RATE = 16_000
READ_FRAME_MS = 20

UtteranceCallback = Callable[["HumanLegUtterance"], None]


@dataclass(frozen=True)
class HumanLegUtterance:
    """One finalized utterance spoken while the human owns the call."""

    speaker: str
    text: str
    started_at: float
    ended_at: float
    transfer_id: str
    participant_identity: str
    stable_id: str


def is_human_identity(identity: str | None) -> bool:
    normalized = (identity or "").strip()
    return normalized == HUMAN_IDENTITY_PREFIX or normalized.startswith(
        f"{HUMAN_IDENTITY_PREFIX}-"
    )


def transfer_id_from_identity(identity: str | None) -> str:
    normalized = (identity or "").strip()
    prefix = f"{HUMAN_IDENTITY_PREFIX}-"
    if normalized.startswith(prefix):
        return normalized[len(prefix) :]
    return ""


@dataclass
class _SpeakerCapture:
    track_sid: str
    participant_identity: str
    speaker: str
    stream: Any
    reader_task: asyncio.Task[None] | None = None
    consumer_task: asyncio.Task[None] | None = None
    vad_stream: Any | None = None
    vad_task: asyncio.Task[None] | None = None
    vad_windows: deque[tuple[float, float]] = field(default_factory=deque)
    seq: int = 0
    speech_started_at: float | None = None
    close_task: asyncio.Task[None] | None = None


def _perf_counter_at(wall_time: float | None) -> float | None:
    if not isinstance(wall_time, (int, float)):
        return None
    return time.perf_counter() - max(0.0, time.time() - wall_time)


def _event_text(event: Any) -> str:
    alternatives = getattr(event, "alternatives", None) or []
    if not alternatives:
        return ""
    return str(getattr(alternatives[0], "text", "") or "").strip()


class HumanLegTranscript:
    """Per-speaker VAD/STT capture for the duration of one human leg."""

    def __init__(
        self,
        *,
        room: rtc.Room,
        caller_identity: str,
        human_identity: str | None,
        transfer_id: str,
        stt_provider: stt.STT,
        on_utterance: UtteranceCallback,
        conversation_id: str = "",
        vad_provider: VAD | None = None,
    ) -> None:
        self._room = room
        self._caller_identity = caller_identity
        self._human_identity = human_identity
        self._transfer_id = transfer_id
        self._stt = stt_provider
        self._vad = vad_provider
        self._manual_flush = bool(
            getattr(getattr(stt_provider, "capabilities", None), "manual_flush", False)
        )
        self._on_utterance = on_utterance
        self._conversation_id = conversation_id
        self._captures: dict[str, _SpeakerCapture] = {}
        self._teardown_tasks: set[asyncio.Task[None]] = set()
        self._track_sequences: dict[str, int] = {}
        self._started = False
        self._closed = False
        self._silence_frame = rtc.AudioFrame.create(
            READ_SAMPLE_RATE, 1, READ_SAMPLE_RATE * READ_FRAME_MS // 1000
        )

    def start(self) -> None:
        if self._started or self._closed:
            return
        self._started = True
        on = getattr(self._room, "on", None)
        if callable(on):
            on("track_subscribed", self._on_track_subscribed)
        for participant in list(
            getattr(self._room, "remote_participants", {}).values()
        ):
            identity = str(getattr(participant, "identity", "") or "")
            if not self._matches(identity):
                continue
            for publication in getattr(
                participant, "track_publications", {}
            ).values():
                track = getattr(publication, "track", None)
                if track is not None:
                    self._attach_track(track, participant)
                elif getattr(publication, "subscribed", False) is False:
                    set_subscribed = getattr(publication, "set_subscribed", None)
                    if callable(set_subscribed):
                        with contextlib.suppress(Exception):
                            set_subscribed(True)

    def _matches(self, identity: str) -> bool:
        if not identity:
            return False
        if identity == self._caller_identity:
            return True
        if self._human_identity:
            return identity == self._human_identity
        return is_human_identity(identity)

    def _speaker_for(self, identity: str) -> str:
        return SPEAKER_HUMAN if is_human_identity(identity) else SPEAKER_CALLER

    def _on_track_subscribed(
        self,
        track: rtc.Track,
        _publication: Any,
        participant: Any,
    ) -> None:
        if self._closed:
            return
        identity = str(getattr(participant, "identity", "") or "")
        if not self._matches(identity):
            return
        self._attach_track(track, participant)

    def _attach_track(self, track: rtc.Track, participant: Any) -> None:
        if self._closed:
            return
        if getattr(track, "kind", None) != rtc.TrackKind.KIND_AUDIO:
            return
        track_sid = str(getattr(track, "sid", "") or "")
        if not track_sid or track_sid in self._captures:
            return
        identity = str(getattr(participant, "identity", "") or "")
        if not self._matches(identity):
            return
        try:
            stream = self._stt.stream()
        except Exception:
            logger.warning(
                "[voice-agent] human-leg STT stream could not start conversation=%s",
                self._conversation_id,
            )
            return
        capture = _SpeakerCapture(
            track_sid=track_sid,
            participant_identity=identity,
            speaker=self._speaker_for(identity),
            stream=stream,
            seq=self._track_sequences.get(track_sid, 0),
        )
        if self._manual_flush and self._vad is not None:
            # IMPORTANT NOTE: manual-flush providers (ElevenLabs, Gemini) only
            # commit an utterance when flushed, so each speaker gets its own VAD
            # stream to find the turn boundaries the agent VAD would give, and
            # its speech span supplies the redaction window.
            try:
                capture.vad_stream = self._vad.stream()
            except Exception:
                logger.warning(
                    "[voice-agent] human-leg VAD stream could not start conversation=%s",
                    self._conversation_id,
                )
        self._captures[track_sid] = capture
        capture.reader_task = asyncio.create_task(
            self._read_track(track, capture),
            name=f"human-leg-read-{track_sid}",
        )
        capture.consumer_task = asyncio.create_task(
            self._consume_events(capture),
            name=f"human-leg-stt-{track_sid}",
        )
        if capture.vad_stream is not None:
            capture.vad_task = asyncio.create_task(
                self._consume_vad(capture),
                name=f"human-leg-vad-{track_sid}",
            )

    async def _consume_vad(self, capture: _SpeakerCapture) -> None:
        started_at: float | None = None
        try:
            async for event in capture.vad_stream:
                if event.type == VADEventType.START_OF_SPEECH:
                    started_at = _perf_counter_at(
                        time.time()
                        - float(getattr(event, "speech_duration", 0.0) or 0.0)
                        - float(getattr(event, "inference_duration", 0.0) or 0.0)
                    )
                elif event.type == VADEventType.END_OF_SPEECH:
                    if self._manual_flush:
                        ended_at = _perf_counter_at(
                            time.time()
                            - float(getattr(event, "silence_duration", 0.0) or 0.0)
                            - float(getattr(event, "inference_duration", 0.0) or 0.0)
                        ) or time.perf_counter()
                        window = (
                            min(started_at, ended_at)
                            if started_at is not None
                            else ended_at,
                            ended_at,
                        )
                        # IMPORTANT NOTE: a noise segment may never produce a
                        # final transcript, so only windows close together stay
                        # pending; a late final masks the union of its windows.
                        while (
                            capture.vad_windows
                            and window[0] - capture.vad_windows[-1][1] > 1.0
                        ):
                            capture.vad_windows.popleft()
                        capture.vad_windows.append(window)
                        with contextlib.suppress(Exception):
                            capture.stream.flush()
                    started_at = None
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug(
                "[voice-agent] human-leg VAD ended unexpectedly conversation=%s speaker=%s",
                self._conversation_id,
                capture.speaker,
                exc_info=True,
            )

    async def _read_track(
        self, track: rtc.Track, capture: _SpeakerCapture
    ) -> None:
        stream = None
        try:
            stream = rtc.AudioStream(
                track,
                sample_rate=READ_SAMPLE_RATE,
                num_channels=1,
                frame_size_ms=READ_FRAME_MS,
            )
            async for event in stream:
                if self._closed:
                    break
                frame = getattr(event, "frame", event)
                if not isinstance(frame, rtc.AudioFrame):
                    continue
                if capture.vad_stream is not None:
                    # IMPORTANT NOTE: VAD receives the frame before the STT so a
                    # flush it triggers can never get ahead of this utterance.
                    with contextlib.suppress(Exception):
                        capture.vad_stream.push_frame(frame)
                try:
                    capture.stream.push_frame(frame)
                except Exception:
                    break
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug(
                "[voice-agent] human-leg audio reader ended unexpectedly conversation=%s",
                self._conversation_id,
                exc_info=True,
            )
        finally:
            self._release_capture(capture, cancel_reader=False)
            if stream is not None:
                with contextlib.suppress(Exception):
                    await stream.aclose()

    async def _consume_events(self, capture: _SpeakerCapture) -> None:
        try:
            async for event in capture.stream:
                self._handle_event(capture, event)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "[voice-agent] human-leg transcription failed conversation=%s speaker=%s error=%s",
                self._conversation_id,
                capture.speaker,
                type(error).__name__,
            )
        finally:
            self._release_capture(capture, cancel_reader=True)

    def _handle_event(self, capture: _SpeakerCapture, event: Any) -> None:
        event_type = getattr(event, "type", None)
        if event_type == stt.SpeechEventType.START_OF_SPEECH:
            capture.speech_started_at = (
                _perf_counter_at(getattr(event, "speech_start_time", None))
                or time.perf_counter()
            )
            return
        if event_type != stt.SpeechEventType.FINAL_TRANSCRIPT:
            return
        text = _event_text(event)
        speech_started_at = capture.speech_started_at
        capture.speech_started_at = None
        vad_window = (
            (
                capture.vad_windows[0][0],
                max(window[1] for window in capture.vad_windows),
            )
            if capture.vad_windows
            else None
        )
        capture.vad_windows.clear()
        if not text:
            return
        received_at = time.perf_counter()
        ended_at = (
            _perf_counter_at(getattr(event, "speech_end_time", None))
            or _perf_counter_at(getattr(event, "created_at", None))
            or received_at
        )
        started_at = (
            _perf_counter_at(getattr(event, "speech_start_time", None))
            or speech_started_at
        )
        if vad_window is not None:
            started_at, ended_at = vad_window
        min_window = max(
            MIN_SPEAKING_WINDOW_SECONDS,
            len(text) / SPEAKING_RATE_CHARS_PER_SECOND,
        )
        if (
            started_at is None
            or started_at >= ended_at
            or ended_at - started_at < min_window
        ):
            # IMPORTANT NOTE: STT timestamps lag the first word, so the
            # redaction window always covers at least the spoken length.
            started_at = ended_at - min_window
        capture.seq += 1
        self._track_sequences[capture.track_sid] = capture.seq
        utterance = HumanLegUtterance(
            speaker=capture.speaker,
            text=text,
            started_at=max(0.0, started_at),
            ended_at=max(0.0, ended_at),
            transfer_id=self._transfer_id,
            participant_identity=capture.participant_identity,
            stable_id=(
                f"human-leg:{self._transfer_id}:{capture.track_sid}:{capture.seq}"
            ),
        )
        try:
            self._on_utterance(utterance)
        except Exception:
            logger.exception(
                "[voice-agent] human-leg utterance persistence failed conversation=%s",
                self._conversation_id,
            )

    def _release_capture(
        self, capture: _SpeakerCapture, *, cancel_reader: bool
    ) -> None:
        if self._captures.get(capture.track_sid) is capture:
            self._captures.pop(capture.track_sid, None)
        if capture.close_task is not None:
            return
        task = asyncio.create_task(
            self._teardown_capture(capture, cancel_reader=cancel_reader),
            name=f"human-leg-close-{capture.track_sid}",
        )
        capture.close_task = task
        self._teardown_tasks.add(task)
        task.add_done_callback(self._teardown_tasks.discard)

    async def _teardown_capture(
        self, capture: _SpeakerCapture, *, cancel_reader: bool
    ) -> None:
        tasks: list[asyncio.Task[None]] = []
        if capture.reader_task is not None:
            if cancel_reader and not capture.reader_task.done():
                capture.reader_task.cancel()
            tasks.append(capture.reader_task)
        if capture.vad_task is not None and not capture.vad_task.done():
            capture.vad_task.cancel()
            tasks.append(capture.vad_task)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if capture.vad_stream is not None:
            with contextlib.suppress(Exception):
                await capture.vad_stream.aclose()
            capture.vad_stream = None
        try:
            for _ in range(STOP_SILENCE_FRAMES):
                capture.stream.push_frame(self._silence_frame)
            capture.stream.end_input()
        except Exception:
            with contextlib.suppress(Exception):
                capture.stream.end_input()
        consumer = capture.consumer_task
        if consumer is not None:
            if not consumer.done():
                _done, pending = await asyncio.wait(
                    [consumer], timeout=STOP_FLUSH_TIMEOUT_SECONDS
                )
                for task in pending:
                    task.cancel()
            await asyncio.gather(consumer, return_exceptions=True)
        with contextlib.suppress(Exception):
            await capture.stream.aclose()

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        off = getattr(self._room, "off", None)
        if callable(off):
            with contextlib.suppress(Exception):
                off("track_subscribed", self._on_track_subscribed)
        captures = list(self._captures.values())
        self._captures.clear()
        for capture in captures:
            self._release_capture(capture, cancel_reader=True)
        tasks = list(self._teardown_tasks)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
