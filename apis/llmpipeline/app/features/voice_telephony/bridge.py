"""Twilio Media Streams <-> LiveKit audio bridge for one escalation leg.

Twilio dials the human, asks them to accept, then opens a Media Streams socket.
This bridge joins the caller's LiveKit room as the human, publishes the Twilio
audio, and forwards the caller's audio back over the socket.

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
        self._caller_track: asyncio.Future[rtc.Track] = (
            asyncio.get_running_loop().create_future()
        )

    async def run(self) -> None:
        await self._room.connect(livekit_ws_url(), self._room_token())
        self._room.on("track_subscribed", self._on_track_subscribed)
        self._subscribe_existing_caller_track()
        track = rtc.LocalAudioTrack.create_audio_track("human-phone", self._source)
        await self._room.local_participant.publish_track(track)

        forwarder = asyncio.create_task(self._forward_caller_audio())
        try:
            await self._read_twilio()
        finally:
            forwarder.cancel()
            await asyncio.gather(forwarder, return_exceptions=True)
            await self._room.disconnect()
            logger.info(
                "[voice-telephony] bridge closed conversation=%s transfer=%s",
                self._claims.conversation_id,
                self._claims.transfer_id,
            )

    def _room_token(self) -> str:
        return (
            AccessToken(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
            .with_identity(self._human_identity)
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
        if (
            track.kind == rtc.TrackKind.KIND_AUDIO
            and participant.identity == self._claims.caller_identity
            and not self._caller_track.done()
        ):
            self._caller_track.set_result(track)

    def _subscribe_existing_caller_track(self) -> None:
        for participant in self._room.remote_participants.values():
            if participant.identity != self._claims.caller_identity:
                continue
            for publication in participant.track_publications.values():
                if publication.track is not None and not self._caller_track.done():
                    self._caller_track.set_result(publication.track)
                    return

    async def _forward_caller_audio(self) -> None:
        try:
            track = await asyncio.wait_for(
                self._caller_track,
                timeout=CALLER_TRACK_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            logger.warning(
                "[voice-telephony] caller track missing conversation=%s",
                self._claims.conversation_id,
            )
            # IMPORTANT NOTE: without the caller's audio the human hears silence,
            # so end the leg instead of keeping a half-duplex call open.
            await self._ws.close(code=CLOSE_UPSTREAM_FAILURE)
            return

        stream = rtc.AudioStream(
            track,
            sample_rate=SAMPLE_RATE,
            num_channels=1,
            frame_size_ms=FRAME_MS,
        )
        try:
            async for frame in stream:
                payload = base64.b64encode(
                    pcm16_to_ulaw(bytes(frame.data))
                ).decode("ascii")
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
