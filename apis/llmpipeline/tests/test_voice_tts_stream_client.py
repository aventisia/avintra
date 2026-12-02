"""Voice-side client for the internal streaming TTS endpoint.

The fake transport asserts the request the worker sends (URL, bearer and
scoping headers, body) and that closing the consumer closes the response.
"""

from __future__ import annotations

import asyncio
import json
from uuid import uuid4

import httpx

from app.core.config import settings, voice_tts_stream_url
from app.features.auth.authenticated_user import User
from app.features.litellm.core.schemas import TTSRequest
from voice_agent import tts_stream_client

STREAM_HOST = "api.test"
STREAM_URL = f"https://{STREAM_HOST}/llmpipeline/api/v2/llm/tts/stream"


def _user() -> User:
    return User(
        user_id=uuid4(),
        username="voice-tester",
        roles=[],
        tenant_id=uuid4(),
        access_token="worker-token",
        space_id="space-1",
        env_type="dev",
    )


def _request() -> TTSRequest:
    return TTSRequest(
        provider="elevenlabs",
        model="eleven_multilingual_v2",
        input="Hello there",
        voice_id="voice-1",
        speed=1.25,
    )


def test_streams_the_endpoint_with_worker_headers(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["headers"] = request.headers
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, content=b"\x00\x01\x02\x03")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(tts_stream_client, "async_httpx_client", lambda: client)
    monkeypatch.setattr(settings, "APP_BASE_URL", STREAM_HOST)

    async def scenario():
        try:
            return [
                chunk
                async for chunk in tts_stream_client.stream_tts_sentence(
                    _request(),
                    _user(),
                )
            ]
        finally:
            await client.aclose()

    chunks = asyncio.run(scenario())

    assert b"".join(chunks) == b"\x00\x01\x02\x03"
    assert captured["method"] == "POST"
    assert captured["url"] == STREAM_URL
    assert captured["headers"]["authorization"] == "Bearer worker-token"
    assert captured["headers"]["x-space-id"] == "space-1"
    assert captured["headers"]["x-env-type"] == "dev"
    assert captured["body"]["provider"] == "elevenlabs"
    assert captured["body"]["model"] == "eleven_multilingual_v2"
    assert captured["body"]["input"] == "Hello there"
    assert captured["body"]["voice_id"] == "voice-1"
    assert captured["body"]["speed"] == 1.25


class _BlockingStream(httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.closed = False
        self._chunks = self._iterate()

    async def _iterate(self):
        yield b"\x00\x01"
        try:
            await asyncio.Event().wait()
        finally:
            self.closed = True

    def __aiter__(self):
        return self._chunks

    async def aclose(self) -> None:
        self.closed = True
        await self._chunks.aclose()


def test_cancellation_closes_the_response(monkeypatch):
    response_stream = _BlockingStream()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=response_stream)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(tts_stream_client, "async_httpx_client", lambda: client)
    monkeypatch.setattr(settings, "APP_BASE_URL", STREAM_HOST)

    async def scenario() -> bool:
        try:
            chunks = tts_stream_client.stream_tts_sentence(_request(), _user())
            assert await chunks.__anext__() == b"\x00\x01"
            await chunks.aclose()
            return response_stream.closed
        finally:
            await client.aclose()

    assert asyncio.run(scenario()) is True


def test_blank_app_base_url_disables_streaming(monkeypatch):
    monkeypatch.setattr(settings, "APP_BASE_URL", "  ")

    assert voice_tts_stream_url() == ""
