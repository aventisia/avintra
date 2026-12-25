"""Consent-gated in-worker call recording.

The worker records the phone conversation and the agent audio to one OGG/Opus
file and uploads it to the tenant's private Azure Blob container, under the
``recordings/`` prefix. The blob path is derived from the conversation, so
WorkspaceAPIs and the retention job can find it without another table.

The capture is the LiveKit Agents SDK's in-process ``RecorderIO`` with one
room-level input channel (caller and human tracks mixed) and the agent output
as the second channel, so no separate Egress service, container, or Redis is
involved and escalation cannot detach the input.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from app.core.config import settings
from app.core.logger import logger
from livekit import rtc
from livekit.agents.voice import io as voice_io

from .consent import ConsentGrant
from .consent.state import PURPOSE_AUDIO
from .metadata import VoiceJobClaims

if TYPE_CHECKING:
    from livekit.agents import AgentSession

QUALITY_RECORDING_ANNOUNCEMENT = "This call is being recorded for quality purposes."

# IMPORTANT NOTE: Azure container names are 3-63 lowercase letters, numbers, or
# hyphens, and must start and end with a letter or number.
_CONTAINER_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")

_RECORDING_SAMPLE_RATE = 48_000
_MIX_FRAME_MS = 20
_MIX_FRAME_SAMPLES = _RECORDING_SAMPLE_RATE * _MIX_FRAME_MS // 1000
_MAX_TRACK_QUEUE_FRAMES = 8
_HUMAN_IDENTITY_PREFIX = "human"


def container_name_is_valid(container_name: str) -> bool:
    return bool(_CONTAINER_NAME_PATTERN.fullmatch(container_name))


def recording_announcement(agent_settings: dict) -> str:
    """Return the notice spoken when the agent waives caller consent."""

    return QUALITY_RECORDING_ANNOUNCEMENT


def recording_storage_configured(container_name: str) -> bool:
    """Whether the tenant container and the Azure connection string are usable."""

    return container_name_is_valid(container_name) and bool(
        settings.AZURE_BLOB_STORAGE_CONNECTION_STRING.strip()
    )


def recording_filename(claims: VoiceJobClaims) -> str:
    """Return the local file name of the call's recording."""

    return f"{claims.conversation_id}.ogg"


def recording_blob_name(claims: VoiceJobClaims) -> str:
    """Return the tenant-container blob path the worker and WorkspaceAPIs share."""

    return f"recordings/{recording_filename(claims)}"


def should_record(
    agent_settings: dict,
    claims: VoiceJobClaims,
    grant: ConsentGrant | None,
) -> bool:
    """Record only with an agent setting and a server-issued grant for this call."""

    return (
        bool(agent_settings.get("callRecording"))
        and grant is not None
        and grant.purpose == PURPOSE_AUDIO
        and grant.conversation_id == claims.conversation_id
    )


def _recording_participant(identity: str, caller_identity: str | None) -> bool:
    if caller_identity is not None and identity == caller_identity:
        return True
    return identity == _HUMAN_IDENTITY_PREFIX or identity.startswith(
        f"{_HUMAN_IDENTITY_PREFIX}-"
    )


class _RoomAudioInput(voice_io.AudioInput):
    """Channel 0 of the recording: caller and human tracks on one clock.

    The mixer emits one 20 ms frame on every tick, silence included, so the
    recorder's wall-clock timeline stays continuous across escalation and
    human disconnect/reconnect while all accepted speakers share the phone
    channel.
    """

    def __init__(self, room: rtc.Room, *, caller_identity: str | None) -> None:
        super().__init__(label="room-conversation")
        self._room = room
        self._caller_identity = caller_identity
        self._track_queues: dict[str, asyncio.Queue[rtc.AudioFrame | None]] = {}
        self._readers: dict[str, asyncio.Task[None]] = {}
        self._output: asyncio.Queue[rtc.AudioFrame | None] = asyncio.Queue(
            maxsize=2
        )
        self._mixer_task: asyncio.Task[None] | None = None
        self._started = False
        self._closed = False

    def attach_room(self) -> None:
        on = getattr(self._room, "on", None)
        if callable(on):
            on("track_subscribed", self._on_track_subscribed)
        for participant in list(
            getattr(self._room, "remote_participants", {}).values()
        ):
            if not self._accepts(participant.identity):
                continue
            for publication in participant.track_publications.values():
                track = getattr(publication, "track", None)
                if track is not None:
                    self._on_track_subscribed(
                        track, publication, participant
                    )
                elif getattr(publication, "subscribed", False) is False:
                    set_subscribed = getattr(publication, "set_subscribed", None)
                    if callable(set_subscribed):
                        with contextlib.suppress(Exception):
                            set_subscribed(True)

    def _accepts(self, identity: str | None) -> bool:
        return bool(identity) and _recording_participant(
            str(identity), self._caller_identity
        )

    def _on_track_subscribed(
        self,
        track: rtc.Track,
        _publication: Any,
        participant: Any,
    ) -> None:
        if self._closed:
            return
        if getattr(track, "kind", None) != rtc.TrackKind.KIND_AUDIO:
            return
        if not self._accepts(getattr(participant, "identity", None)):
            return
        track_sid = getattr(track, "sid", None)
        if not track_sid or track_sid in self._readers:
            return
        queue: asyncio.Queue[rtc.AudioFrame | None] = asyncio.Queue(
            maxsize=_MAX_TRACK_QUEUE_FRAMES
        )
        self._track_queues[track_sid] = queue
        self._readers[track_sid] = asyncio.create_task(
            self._read_track(track, track_sid, queue),
            name=f"recording-track-{track_sid}",
        )

    async def _read_track(
        self,
        track: rtc.Track,
        track_sid: str,
        queue: asyncio.Queue[rtc.AudioFrame | None],
    ) -> None:
        stream = None
        try:
            stream = rtc.AudioStream(
                track,
                sample_rate=_RECORDING_SAMPLE_RATE,
                num_channels=1,
                frame_size_ms=_MIX_FRAME_MS,
            )
            async for event in stream:
                frame = getattr(event, "frame", event)
                if not isinstance(frame, rtc.AudioFrame):
                    continue
                if queue.full():
                    with contextlib.suppress(asyncio.QueueEmpty):
                        queue.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait(frame)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug(
                "[voice-agent] call recording track reader ended unexpectedly",
                exc_info=True,
            )
        finally:
            if self._readers.get(track_sid) is asyncio.current_task():
                self._readers.pop(track_sid, None)
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(None)
            if stream is not None:
                with contextlib.suppress(Exception):
                    await stream.aclose()

    async def _mix_loop(self) -> None:
        next_tick = time.monotonic()
        while not self._closed:
            mix = np.zeros(_MIX_FRAME_SAMPLES, dtype=np.int32)
            for sid, queue in list(self._track_queues.items()):
                frame = None
                while True:
                    try:
                        item = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                    if item is None:
                        if self._track_queues.get(sid) is queue:
                            self._track_queues.pop(sid, None)
                        break
                    frame = item
                    break
                if frame is None:
                    continue
                samples = np.frombuffer(frame.data, dtype=np.int16)
                if frame.num_channels > 1:
                    samples = samples.reshape(-1, frame.num_channels).mean(axis=1)
                length = min(len(samples), _MIX_FRAME_SAMPLES)
                if length:
                    mix[:length] += samples[:length]
            pcm = np.clip(mix, -32768, 32767).astype(np.int16).tobytes()
            mixed = rtc.AudioFrame(
                data=pcm,
                sample_rate=_RECORDING_SAMPLE_RATE,
                num_channels=1,
                samples_per_channel=_MIX_FRAME_SAMPLES,
            )
            try:
                self._output.put_nowait(mixed)
            except asyncio.QueueFull:
                # IMPORTANT NOTE: the recorder is behind; keep the latest frame
                # so the recording stays live instead of accumulating delay.
                with contextlib.suppress(asyncio.QueueEmpty):
                    self._output.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    self._output.put_nowait(mixed)
            next_tick += _MIX_FRAME_MS / 1000
            delay = next_tick - time.monotonic()
            if delay < -0.1:
                next_tick = time.monotonic()
                delay = 0.0
            if delay > 0:
                await asyncio.sleep(delay)

    async def __anext__(self) -> rtc.AudioFrame:
        if self._closed:
            raise StopAsyncIteration
        if not self._started:
            self._started = True
            self._mixer_task = asyncio.create_task(
                self._mix_loop(), name="recording-room-mixer"
            )
        try:
            item = await self._output.get()
        except asyncio.CancelledError:
            raise
        if item is None:
            raise StopAsyncIteration
        return item

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        off = getattr(self._room, "off", None)
        if callable(off):
            with contextlib.suppress(Exception):
                off("track_subscribed", self._on_track_subscribed)
        if self._mixer_task is not None and not self._mixer_task.done():
            self._mixer_task.cancel()
            await asyncio.gather(self._mixer_task, return_exceptions=True)
        self._mixer_task = None
        readers = list(self._readers.values())
        for task in readers:
            task.cancel()
        if readers:
            await asyncio.gather(*readers, return_exceptions=True)
        self._readers.clear()
        self._track_queues.clear()
        with contextlib.suppress(asyncio.QueueFull):
            self._output.put_nowait(None)


class RecordingManager:
    """One in-worker recording of the call's conversation and agent audio."""

    def __init__(
        self,
        session: AgentSession,
        path: Path,
        *,
        room: rtc.Room | None = None,
        caller_identity: str | None = None,
    ) -> None:
        self._session = session
        self._path = path
        self._room = room
        self._caller_identity = caller_identity
        self._recorder = None
        self._room_input: _RoomAudioInput | None = None
        self._input_pump: asyncio.Task[None] | None = None
        self._started_at = datetime.now(UTC)

    @property
    def path(self) -> Path:
        return self._path

    @property
    def started_at(self) -> datetime:
        return self._started_at

    async def start(self) -> None:
        if self._recorder is not None:
            return
        if self._session.output.audio is None:
            raise RuntimeError("agent session audio is not ready")
        if self._room is None:
            raise RuntimeError("voice room is not ready")

        # IMPORTANT NOTE: RecorderIO is the SDK's own internal recorder, not a
        # public module; livekit-agents is pinned and a test guards the contract.
        from livekit.agents.voice.recorder_io import RecorderIO

        recorder = RecorderIO(
            agent_session=self._session,
            sample_rate=48_000,
            constant_bit_rate=True,
        )
        room_input = _RoomAudioInput(
            self._room, caller_identity=self._caller_identity
        )
        room_input.attach_room()
        # IMPORTANT NOTE: the room mixer drives channel 0 independently of
        # AgentSession.input, which escalation disables and the human never
        # joins; the agent output stays the second channel through the SDK tap.
        recorded_input = recorder.record_input(room_input)
        self._session.output.audio = recorder.record_output(
            self._session.output.audio
        )
        self._recorder = recorder
        self._room_input = room_input
        await recorder.start(output_path=self._path)
        self._input_pump = asyncio.create_task(
            self._pump_input(recorded_input), name="recording-input-pump"
        )
        # IMPORTANT NOTE: the sidecar and the player use wall-clock time; redaction
        # offsets use perf_counter, so the two clocks are never mixed.
        self._started_at = datetime.fromtimestamp(
            recorder.recording_started_at or time.time(), UTC
        )

    async def _pump_input(self, recorded_input: Any) -> None:
        try:
            async for _frame in recorded_input:
                pass
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug(
                "[voice-agent] call recording input pump ended", exc_info=True
            )

    async def stop(self) -> None:
        if self._input_pump is not None and not self._input_pump.done():
            self._input_pump.cancel()
            await asyncio.gather(self._input_pump, return_exceptions=True)
        self._input_pump = None
        if self._room_input is not None:
            await self._room_input.aclose()
            self._room_input = None
        if self._recorder is not None:
            # IMPORTANT NOTE: the SDK's output tap keeps forwarding frames after
            # aclose, so the call's audio continues to flow without the recorder.
            await self._recorder.aclose()
            self._recorder = None

    async def discard(self) -> None:
        try:
            await self.stop()
        except Exception:
            logger.exception("[voice-agent] call recording discard failed")
        try:
            self._path.unlink(missing_ok=True)
        except OSError:
            logger.exception("[voice-agent] call recording file could not be deleted")


async def start_recording(
    agent_session: AgentSession | None,
    path: Path,
    claims: VoiceJobClaims,
    agent_settings: dict,
    grant: ConsentGrant | None,
    room: rtc.Room | None = None,
    caller_identity: str | None = None,
) -> RecordingManager | None:
    """Start the in-worker recorder only from a server-issued grant; never fail the call."""

    if not should_record(agent_settings, claims, grant):
        return None

    if agent_session is None:
        logger.warning(
            "[voice-agent] call recording is enabled but the agent session is not ready conversation=%s",
            claims.conversation_id,
        )
        return None

    if not recording_storage_configured(claims.tenant_container):
        logger.warning(
            "[voice-agent] call recording is enabled but Azure storage is not configured conversation=%s",
            claims.conversation_id,
        )
        return None

    manager = RecordingManager(
        agent_session,
        path,
        room=room,
        caller_identity=caller_identity,
    )
    try:
        await manager.start()
    except Exception:
        logger.exception(
            "[voice-agent] call recording failed to start conversation=%s",
            claims.conversation_id,
        )
        await manager.discard()
        return None

    logger.info(
        "[voice-agent] call recording started conversation=%s",
        claims.conversation_id,
    )
    return manager
