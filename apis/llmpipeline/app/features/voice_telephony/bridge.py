"""Twilio Media Streams <-> LiveKit audio bridge for one phone leg.

Twilio dials a human for an escalation, or answers an inbound call. Either way it
opens a Media Streams socket. This bridge joins the caller's LiveKit room, either
as the human (escalation leg) or as the caller (phone gateway), publishes the
Twilio audio, and forwards the room's audio back over the socket.

IMPORTANT NOTE: python:3.12-slim is the last image with ``audioop``; the μ-law
tables below keep the gateway working when the image moves to 3.13.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import struct
from dataclasses import dataclass

from livekit import rtc
from livekit.api import AccessToken, VideoGrants
from starlette.websockets import WebSocket

from app.core.config import livekit_ws_url, settings
from app.core.logger import logger

HUMAN_IDENTITY_PREFIX = "human"
HUMAN_SIDE = "human"
CALLER_SIDE = "caller"
CLOSE_UPSTREAM_FAILURE = 1011
SAMPLE_RATE = 8000
FRAME_MS = 20
CALLER_TRACK_TIMEOUT_SECONDS = 30.0

_ULAW_BIAS = 33
_ULAW_CLIP = 32635
_ULAW_SEGMENT_ENDS = (0x3F, 0x7F, 0xFF, 0x1FF, 0x3FF, 0x7FF, 0xFFF, 0x1FFF)


def _ulaw_to_linear(value: int) -> int:
    value = ~value & 0xFF
    sign = value & 0x80
    exponent = (value >> 4) & 0x07
    mantissa = value & 0x0F
    sample = (((mantissa << 3) + 132) << exponent) - 132
    return -sample if sign else sample


def _linear_to_ulaw(sample: int) -> int:
    sample >>= 2
    if sample < 0:
        sample = -sample
        mask = 0x7F
    else:
        mask = 0xFF
    sample = min(sample, _ULAW_CLIP) + _ULAW_BIAS
    segment = 8
    for index, end in enumerate(_ULAW_SEGMENT_ENDS):
        if sample <= end:
            segment = index
            break
    if segment >= 8:
        return 0x7F ^ mask
    return (((segment << 4) | ((sample >> (segment + 1)) & 0x0F)) ^ mask)


_ULAW_DECODE = tuple(struct.pack("<h", _ulaw_to_linear(value)) for value in range(256))
_ULAW_ENCODE = bytes(_linear_to_ulaw(value) for value in range(-32768, 32768))


def ulaw_to_pcm16(payload: bytes) -> bytes:
    """Decode G.711 μ-law bytes to 16-bit little-endian PCM."""

    return b"".join(_ULAW_DECODE[value] for value in payload)


def pcm16_to_ulaw(pcm: bytes) -> bytes:
    """Encode 16-bit little-endian PCM to G.711 μ-law bytes."""

    return bytes(
        _ULAW_ENCODE[sample + 32768]
        for (sample,) in struct.iter_unpack("<h", pcm)
    )


@dataclass(frozen=True)
class TransferClaims:
    """The verified claims of one phone transfer token."""

    tenant_id: str
    conversation_id: str
    room_name: str
    transfer_id: str
    caller_identity: str
    side: str = HUMAN_SIDE


class TelephonyBridge:
    """Carries one accepted human leg between Twilio and the caller room."""

    def __init__(
        self,
        websocket: WebSocket,
        claims: TransferClaims,
        stream_sid: str,
    ) -> None:
        self._ws = websocket
        self._claims = claims
        self._stream_sid = stream_sid
        self._human_identity = (
            f"{HUMAN_IDENTITY_PREFIX}-{claims.transfer_id}"
            if claims.transfer_id
            else HUMAN_IDENTITY_PREFIX
        )
        self._room = rtc.Room()
        self._source = rtc.AudioSource(SAMPLE_RATE, 1)
        self._first_track: asyncio.Future[rtc.Track] = (
            asyncio.get_running_loop().create_future()
        )
        self._forwarders: set[asyncio.Task] = set()
        self._forwarded_tracks: set[str] = set()
        self._send_lock = asyncio.Lock()

    async def run(self) -> None:
        await self._room.connect(livekit_ws_url(), self._room_token())
        self._room.on("track_subscribed", self._on_track_subscribed)
        self._room.on("track_unsubscribed", self._on_track_unsubscribed)
        self._subscribe_existing_tracks()
        track = rtc.LocalAudioTrack.create_audio_track("phone-audio", self._source)
        # IMPORTANT NOTE: LiveKit's RoomIO only links SOURCE_MICROPHONE tracks, so an
        # untyped phone track is subscribed but never reaches the agent's audio input.
        await self._room.local_participant.publish_track(
            track,
            rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
        )

        readiness = asyncio.create_task(self._await_forwardable_track())
        try:
            await self._read_twilio()
        finally:
            readiness.cancel()
            for forwarder in list(self._forwarders):
                forwarder.cancel()
            await asyncio.gather(readiness, *self._forwarders, return_exceptions=True)
            await self._room.disconnect()
            logger.info(
                "[voice-telephony] bridge closed conversation=%s transfer=%s side=%s",
                self._claims.conversation_id,
                self._claims.transfer_id,
                self._claims.side,
            )

    def _room_token(self) -> str:
        # IMPORTANT NOTE: a caller-side gateway joins as the conversation's caller so the
        # worker waits for, and talks to, the phone as if it were the browser caller.
        identity = (
            self._claims.caller_identity
            if self._claims.side == CALLER_SIDE
            else self._human_identity
        )
        return (
            AccessToken(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
            .with_identity(identity)
            .with_grants(
                VideoGrants(
                    room_join=True,
                    room=self._claims.room_name,
                    can_publish=True,
                    can_subscribe=True,
                )
            )
            .to_jwt()
        )

    async def _read_twilio(self) -> None:
        while True:
            try:
                event = json.loads(await self._ws.receive_text())
            except ValueError:
                logger.warning(
                    "[voice-telephony] ignored a malformed Twilio frame conversation=%s",
                    self._claims.conversation_id,
                )
                continue
            if not isinstance(event, dict):
                continue

            kind = event.get("event")
            if kind == "media":
                await self._publish_media(event.get("media") or {})
            elif kind == "stop":
                return

    async def _publish_media(self, media: dict) -> None:
        payload = media.get("payload")
        if not payload:
            return
        try:
            pcm = ulaw_to_pcm16(base64.b64decode(payload))
        except (binascii.Error, ValueError):
            logger.warning(
                "[voice-telephony] ignored undecodable media conversation=%s",
                self._claims.conversation_id,
            )
            return
        length = len(pcm) // 2
        if length <= 0:
            return
        frame = rtc.AudioFrame.create(SAMPLE_RATE, 1, length)
        frame.data[:] = memoryview(pcm).cast("h")
        await self._source.capture_frame(frame)

    def _on_track_subscribed(
        self,
        track: rtc.Track,
        _publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ) -> None:
        if track.kind != rtc.TrackKind.KIND_AUDIO or not self._is_forwardable(participant):
            return
        if track.sid in self._forwarded_tracks:
            return
        self._forwarded_tracks.add(track.sid)

        if not self._first_track.done():
            self._first_track.set_result(track)

        forwarder = asyncio.create_task(self._forward_track(track))
        self._forwarders.add(forwarder)
        forwarder.add_done_callback(self._forwarders.discard)

    def _on_track_unsubscribed(
        self,
        track: rtc.Track,
        _publication: rtc.RemoteTrackPublication,
        _participant: rtc.RemoteParticipant,
    ) -> None:
        self._forwarded_tracks.discard(track.sid)

    def _is_forwardable(self, participant: rtc.RemoteParticipant) -> bool:
        # In caller mode the gateway itself is the caller, so every other participant
        # (agent, then an escalation human) is forwarded to the phone.
        if self._claims.side == CALLER_SIDE:
            return participant.identity != self._claims.caller_identity
        return participant.identity == self._claims.caller_identity

    def _subscribe_existing_tracks(self) -> None:
        for participant in self._room.remote_participants.values():
            if not self._is_forwardable(participant):
                continue
            for publication in participant.track_publications.values():
                if publication.track is not None:
                    self._on_track_subscribed(publication.track, publication, participant)

    async def _await_forwardable_track(self) -> None:
        try:
            await asyncio.wait_for(
                asyncio.shield(self._first_track),
                timeout=CALLER_TRACK_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            logger.warning(
                "[voice-telephony] caller track missing conversation=%s side=%s",
                self._claims.conversation_id,
                self._claims.side,
            )
            # IMPORTANT NOTE: without remote audio the phone hears silence, so end the
            # leg instead of keeping a half-duplex call open.
            await self._ws.close(code=CLOSE_UPSTREAM_FAILURE)

    async def _forward_track(self, track: rtc.Track) -> None:
        stream = rtc.AudioStream(
            track,
            sample_rate=SAMPLE_RATE,
            num_channels=1,
            frame_size_ms=FRAME_MS,
        )
        try:
            async for event in stream:
                frame = getattr(event, "frame", event)
                payload = base64.b64encode(
                    pcm16_to_ulaw(bytes(frame.data))
                ).decode("ascii")
                async with self._send_lock:
                    await self._ws.send_text(
                        json.dumps(
                            {
                                "event": "media",
                                "streamSid": self._stream_sid,
                                "media": {"payload": payload},
                            }
                        )
                    )
        finally:
            await stream.aclose()
