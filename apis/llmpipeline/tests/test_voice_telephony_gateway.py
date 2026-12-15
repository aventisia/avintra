"""Twilio media gateway tests for Voice Agent Phase 5, Phases 2-3.

The μ-law tables are checked against the CPython ``audioop`` reference so the
bridge keeps byte-exact Twilio audio after the base image drops ``audioop``.
The stream entrypoint checks the media format and the transfer credential
before it touches LiveKit. The caller-side gateway forwards the agent, and then
an escalation human, to the phone.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_telephony_gateway.py -q
"""

from __future__ import annotations

import asyncio
import base64
import json
import struct
import time
from types import SimpleNamespace

import jwt
import pytest
from livekit import rtc

from app.core.config import settings
from app.features.auth.audience import jwt_audience
from app.features.voice_telephony import bridge as bridge_module
from app.features.voice_telephony import router as telephony_router
from app.features.voice_telephony.bridge import (
    CALLER_SIDE,
    HUMAN_SIDE,
    TelephonyBridge,
    pcm16_to_ulaw,
    ulaw_to_pcm16,
)

TENANT_ID = "11111111-1111-1111-1111-111111111111"
ROOM_NAME = "voice-room"
CALLER_IDENTITY = "caller-1"

FULL_SCALE_PCM = b"".join(struct.pack("<h", value) for value in range(-32768, 32768))
EVERY_ULAW_BYTE = bytes(range(256))


class _WebSocket:
    query_params: dict[str, str] = {}


@pytest.fixture(autouse=True)
def _telephony_settings(monkeypatch):
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "telephony-test-secret")
    monkeypatch.setattr(settings, "APP_BASE_URL", "voice.example.com")


def _token(**overrides) -> str:
    audience = jwt_audience()
    claims = {
        "scope": "voice-telephony",
        "side": "human",
        "tntid": TENANT_ID,
        "conversation_id": "conversation-1",
        "room_name": ROOM_NAME,
        "transfer_id": "transfer-1",
        "caller_identity": CALLER_IDENTITY,
        "aud": audience,
        "iss": audience,
        "exp": int(time.time()) + 60,
    }
    claims.update(overrides)
    return jwt.encode(claims, settings.JWT_SECRET_KEY, algorithm="HS512")


def _start(token: str, *, encoding: str = "audio/x-mulaw", sample_rate: int = 8000) -> dict:
    return {
        "event": "start",
        "start": {
            "streamSid": "stream-1",
            "mediaFormat": {"encoding": encoding, "sampleRate": sample_rate},
            "customParameters": {"token": token},
        },
    }


def test_ulaw_tables_match_the_cpython_reference() -> None:
    audioop = pytest.importorskip("audioop")

    assert pcm16_to_ulaw(FULL_SCALE_PCM) == audioop.lin2ulaw(FULL_SCALE_PCM, 2)
    assert ulaw_to_pcm16(EVERY_ULAW_BYTE) == audioop.ulaw2lin(EVERY_ULAW_BYTE, 2)


def test_ulaw_round_trip_keeps_the_sample_count() -> None:
    assert len(pcm16_to_ulaw(FULL_SCALE_PCM)) == len(FULL_SCALE_PCM) // 2
    assert len(ulaw_to_pcm16(EVERY_ULAW_BYTE)) == len(EVERY_ULAW_BYTE) * 2


def test_start_accepts_a_human_transfer_token() -> None:
    start = _start(_token())["start"]

    claims = telephony_router._claims_from_start(_WebSocket(), start)

    assert claims is not None
    assert claims.tenant_id == TENANT_ID
    assert claims.room_name == ROOM_NAME
    assert claims.caller_identity == CALLER_IDENTITY
    assert claims.conversation_id == "conversation-1"
    assert claims.transfer_id == "transfer-1"


def test_start_accepts_a_caller_gateway_token() -> None:
    start = _start(_token(side=CALLER_SIDE, transfer_id=""))["start"]

    claims = telephony_router._claims_from_start(_WebSocket(), start)

    assert claims is not None
    assert claims.side == CALLER_SIDE
    assert claims.transfer_id == ""
    assert claims.caller_identity == CALLER_IDENTITY


def _bridge(side: str) -> TelephonyBridge:
    token = _token(side=side, transfer_id="" if side == CALLER_SIDE else "transfer-1")

    async def build() -> TelephonyBridge:
        claims = telephony_router._claims_from_start(
            _WebSocket(), _start(token)["start"]
        )
        assert claims is not None
        return TelephonyBridge(_WebSocket(), claims, "stream-1")

    return asyncio.run(build())


def test_caller_gateway_forwards_the_agent_and_then_the_escalation_human() -> None:
    bridge = _bridge(CALLER_SIDE)

    assert not bridge._is_forwardable(SimpleNamespace(identity=CALLER_IDENTITY))
    assert bridge._is_forwardable(SimpleNamespace(identity="agent-1"))
    assert bridge._is_forwardable(SimpleNamespace(identity="human-transfer-1"))


def test_human_gateway_forwards_only_the_caller() -> None:
    bridge = _bridge(HUMAN_SIDE)

    assert bridge._is_forwardable(SimpleNamespace(identity=CALLER_IDENTITY))
    assert not bridge._is_forwardable(SimpleNamespace(identity="agent-1"))


def test_caller_gateway_joins_the_room_as_the_caller(monkeypatch) -> None:
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "livekit-key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "livekit-secret")

    payload = jwt.decode(
        _bridge(CALLER_SIDE)._room_token(),
        options={"verify_signature": False},
    )

    assert payload["sub"] == CALLER_IDENTITY


def test_human_gateway_joins_the_room_as_the_transfer_human(monkeypatch) -> None:
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "livekit-key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "livekit-secret")

    payload = jwt.decode(
        _bridge(HUMAN_SIDE)._room_token(),
        options={"verify_signature": False},
    )

    assert payload["sub"] == "human-transfer-1"


def test_bridge_publishes_phone_audio_as_a_microphone_track(monkeypatch) -> None:
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "livekit-key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "livekit-secret")
    bridge = _bridge(CALLER_SIDE)
    published = []

    class _LocalParticipant:
        async def publish_track(self, track, options=None) -> None:
            published.append(options)

    class _Room:
        remote_participants: dict = {}
        local_participant = _LocalParticipant()

        def on(self, *_args) -> None:
            pass

        async def connect(self, _url: str, _token: str) -> None:
            pass

        async def disconnect(self) -> None:
            pass

    class _LocalTrack:
        @staticmethod
        def create_audio_track(_name: str, _source) -> object:
            return object()

    async def receive_text() -> str:
        return json.dumps({"event": "stop"})

    bridge._room = _Room()
    bridge._ws = SimpleNamespace(receive_text=receive_text)
    monkeypatch.setattr(bridge_module.rtc, "LocalAudioTrack", _LocalTrack)

    asyncio.run(bridge.run())

    assert len(published) == 1
    assert published[0].source == bridge_module.rtc.TrackSource.SOURCE_MICROPHONE


@pytest.mark.parametrize(
    "wrap_event",
    [True, False],
    ids=["frame-event", "raw-frame"],
)
def test_forward_track_sends_audio_frame_events_as_mulaw_media(
    monkeypatch,
    wrap_event: bool,
) -> None:
    bridge = _bridge(CALLER_SIDE)
    sent: list[dict] = []

    async def send_text(payload: str) -> None:
        sent.append(json.loads(payload))

    bridge._ws = SimpleNamespace(send_text=send_text)
    pcm = struct.pack("<h", 1000) * 160
    frame = rtc.AudioFrame(
        data=pcm,
        sample_rate=8000,
        num_channels=1,
        samples_per_channel=160,
    )

    class _AudioStream:
        def __init__(self, events):
            self._events = iter(events)

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._events)
            except StopIteration:
                raise StopAsyncIteration

        async def aclose(self) -> None:
            pass

    monkeypatch.setattr(
        bridge_module.rtc,
        "AudioStream",
        lambda *args, **kwargs: _AudioStream(
            [rtc.AudioFrameEvent(frame) if wrap_event else frame]
        ),
    )

    asyncio.run(bridge._forward_track(SimpleNamespace()))

    assert sent == [
        {
            "event": "media",
            "streamSid": "stream-1",
            "media": {
                "payload": base64.b64encode(pcm16_to_ulaw(pcm)).decode("ascii")
            },
        }
    ]


def test_start_rejects_a_token_for_another_scope() -> None:
    start = _start(_token(scope="voice-worker"))["start"]

    assert telephony_router._claims_from_start(_WebSocket(), start) is None


def test_start_rejects_a_non_human_side_token() -> None:
    start = _start(_token(side="agent"))["start"]

    assert telephony_router._claims_from_start(_WebSocket(), start) is None


def test_start_rejects_a_human_token_without_a_transfer_id() -> None:
    start = _start(_token(transfer_id=""))["start"]

    assert telephony_router._claims_from_start(_WebSocket(), start) is None


def test_unsubscribed_tracks_are_pruned() -> None:
    bridge = _bridge(CALLER_SIDE)
    bridge._forwarded_tracks.add("TR1")

    bridge._on_track_unsubscribed(SimpleNamespace(sid="TR1"), None, None)

    assert bridge._forwarded_tracks == set()


def test_start_rejects_a_token_without_a_room_binding() -> None:
    start = _start(_token(room_name=""))["start"]

    assert telephony_router._claims_from_start(_WebSocket(), start) is None


def test_start_rejects_an_unsigned_or_foreign_token() -> None:
    foreign = jwt.encode(
        {
            "scope": "voice-telephony",
            "side": "human",
            "room_name": ROOM_NAME,
            "caller_identity": CALLER_IDENTITY,
            "aud": jwt_audience(),
            "iss": jwt_audience(),
            "exp": int(time.time()) + 60,
        },
        "another-secret",
        algorithm="HS512",
    )

    assert telephony_router._claims_from_start(_WebSocket(), _start(foreign)["start"]) is None


def test_start_rejects_audio_that_is_not_8000_hz_mulaw() -> None:
    assert (
        telephony_router._claims_from_start(
            _WebSocket(), _start(_token(), encoding="pcm")["start"]
        )
        is None
    )
    assert (
        telephony_router._claims_from_start(
            _WebSocket(), _start(_token(), sample_rate=16000)["start"]
        )
        is None
    )


def test_start_rejects_a_token_from_the_query_string() -> None:
    start = _start("")["start"]
    start["customParameters"] = {}

    class _QueryWebSocket:
        query_params = {"token": _token()}

    assert telephony_router._claims_from_start(_QueryWebSocket(), start) is None


def test_start_ignores_malformed_frames_before_the_start_event() -> None:
    frames = iter(["not json", "[]", json.dumps(_start(_token()))])

    class _StreamSocket:
        async def receive_text(self) -> str:
            return next(frames)

    start = asyncio.run(telephony_router._wait_for_start(_StreamSocket()))

    assert start is not None
    assert start["streamSid"] == "stream-1"
