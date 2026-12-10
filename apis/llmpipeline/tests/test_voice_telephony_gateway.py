"""Twilio media gateway tests for Voice Agent Phase 5, Phase 2.

The μ-law tables are checked against the CPython ``audioop`` reference so the
bridge keeps byte-exact Twilio audio after the base image drops ``audioop``.
The stream entrypoint checks the media format and the transfer credential
before it touches LiveKit.

Run from ``apis/llmpipeline``:

    ./.venv/Scripts/python.exe -m pytest tests/test_voice_telephony_gateway.py -q
"""

from __future__ import annotations

import asyncio
import json
import struct
import time

import jwt
import pytest

from app.core.config import settings
from app.features.auth.audience import jwt_audience
from app.features.voice_telephony import router as telephony_router
from app.features.voice_telephony.bridge import pcm16_to_ulaw, ulaw_to_pcm16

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


def test_start_rejects_a_token_for_another_scope() -> None:
    start = _start(_token(scope="voice-worker"))["start"]

    assert telephony_router._claims_from_start(_WebSocket(), start) is None


def test_start_rejects_a_non_human_side_token() -> None:
    start = _start(_token(side="agent"))["start"]

    assert telephony_router._claims_from_start(_WebSocket(), start) is None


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
