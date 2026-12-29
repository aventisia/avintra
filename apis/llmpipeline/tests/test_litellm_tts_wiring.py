"""LiteLLM TTS request/response wiring tests for #382.

The LiteLLM transport is stubbed: no network, no provider credentials, and no
vault call. The tests exercise the llmpipeline boundary the Studio voice-preview
control depends on: the canonical ``POST /v2/llm/tts/synthesize`` route, its
``credential_name`` trimming, the provider `synthesize` transport passthrough,
and the base64 ``TTSResponse`` contract.

Run from ``apis/llmpipeline``:

    ./.venv/Scripts/python.exe -m pytest tests/test_litellm_tts_wiring.py -q
"""
from __future__ import annotations

import asyncio
import base64
import json
import traceback
import uuid

import httpx
import jwt
import pytest
from fastapi import FastAPI, HTTPException
from starlette.testclient import TestClient

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.elevenlabs_provider import sdk as elevenlabs_sdk
from app.features.elevenlabs_provider.sdk import ElevenLabsCallError
from app.features.litellm.core import litellm_service as litellm_service_module
from app.features.litellm.core.background_usage import drain_usage_posts
from app.features.litellm.core.credentials import CredentialResolution
from app.features.litellm.core.litellm_service import litellm_service
from app.features.litellm.core.schemas import PronunciationEntry, TTSRequest, TTSResponse
from app.features.litellm.tts import litellm_tts_provider as tts_provider
from app.features.litellm.tts import routes as tts_routes
from app.features.litellm.tts.litellm_tts_provider import (
    STREAM_OUTPUT_FORMAT,
    LiteLLMTTSProvider,
    supports_streaming,
)

PATH = "/v2/llm/tts/synthesize"
STREAM_PATH = "/v2/llm/tts/stream"

# A minimal RIFF/WAVE payload; only its exact bytes are asserted, never decoded
# or played.
FIXED_AUDIO = b"RIFF$\x00\x00\x00WAVEfmt "
ELEVENLABS_SECRET = "sk-test-secret-key-1234567890"  # gitleaks:allow


def _user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="tts-tester",
        email="tts-tester@example.com",
        roles=["User"],
        tenant_id=uuid.uuid4(),
    )


def _access_token() -> str:
    audience = f"https://{settings.APP_BASE_URL}"
    payload = {
        "uid": str(uuid.uuid4()),
        "uname": "tts-tester",
        "email": "tts-tester@example.com",
        "tntid": str(uuid.uuid4()),
        "http://schemas.microsoft.com/ws/2008/06/identity/claims/role": ["User"],
        "aud": audience,
        "iss": audience,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS512")


def _byok_request(**overrides) -> TTSRequest:
    fields = {
        "provider": "openai",
        "model": "tts-1",
        "input": "Hello there",
        "voice_id": "alloy",
        "language": "en",
        "speed": 1.25,
        "credential_name": "preview-credential",
    }
    fields.update(overrides)
    return TTSRequest(**fields)


def test_elevenlabs_synthesize_uses_the_sdk_not_litellm(monkeypatch):
    captured: dict = {}

    async def _synthesize(credentials, model, input, voice, speed):
        captured.update(
            {
                "credentials": credentials,
                "model": model,
                "input": input,
                "voice": voice,
                "speed": speed,
            }
        )
        return b"mp3-bytes"

    async def _must_not_call_litellm(**kwargs):
        raise AssertionError("LiteLLM must not serve ElevenLabs speech")

    monkeypatch.setattr(elevenlabs_sdk, "synthesize", _synthesize)
    monkeypatch.setattr(litellm_service_module.litellm, "aspeech", _must_not_call_litellm)
    monkeypatch.setattr(
        litellm_service_module,
        "resolve_credentials",
        lambda *args, **kwargs: CredentialResolution(
            kwargs={"api_key": "el-key", "api_base": "https://api.elevenlabs.io/v1"}
        ),
    )

    audio = asyncio.run(
        litellm_service.synthesize(
            "elevenlabs",
            "eleven_multilingual_v2",
            input="Hello there",
            voice="voice-1",
            speed=1.25,
            credential_name="my-key",
            user=_user(),
        )
    )

    assert audio == b"mp3-bytes"
    assert captured == {
        "credentials": {"api_key": "el-key", "api_base": "https://api.elevenlabs.io/v1"},
        "model": "eleven_multilingual_v2",
        "input": "Hello there",
        "voice": "voice-1",
        "speed": 1.25,
    }


def test_elevenlabs_synthesize_translates_a_short_voice_name(monkeypatch):
    voices: list[str] = []

    async def _synthesize(credentials, model, input, voice, speed):
        voices.append(voice)
        return b"mp3-bytes"

    monkeypatch.setattr(elevenlabs_sdk, "synthesize", _synthesize)
    monkeypatch.setattr(
        litellm_service_module,
        "resolve_credentials",
        lambda *args, **kwargs: CredentialResolution(kwargs={"api_key": "el-key"}),
    )

    asyncio.run(
        litellm_service.synthesize(
            "elevenlabs", "eleven_multilingual_v2", input="Hi", voice="alloy", user=_user()
        )
    )

    assert voices == ["21m00Tcm4TlvDq8ikWAM"]


def test_elevenlabs_synthesize_strips_the_catalog_prefix(monkeypatch):
    captured: dict = {}

    async def _synthesize(credentials, model, input, voice, speed):
        captured["model"] = model
        return b"mp3-bytes"

    monkeypatch.setattr(elevenlabs_sdk, "synthesize", _synthesize)
    monkeypatch.setattr(
        litellm_service_module,
        "resolve_credentials",
        lambda *args, **kwargs: CredentialResolution(
            kwargs={"api_key": "el-key", "api_base": "https://api.elevenlabs.io/v1"}
        ),
    )

    audio = asyncio.run(
        litellm_service.synthesize(
            "elevenlabs",
            "elevenlabs/eleven_multilingual_v2",
            input="Hello there",
            voice="voice-1",
            credential_name="my-key",
            user=_user(),
        )
    )

    assert audio == b"mp3-bytes"
    assert captured["model"] == "eleven_multilingual_v2"


def test_elevenlabs_synthesize_surfaces_a_readable_error(monkeypatch):
    async def _synthesize(*args, **kwargs):
        raise ElevenLabsCallError("Invalid API key [hidden]", 401)

    monkeypatch.setattr(elevenlabs_sdk, "synthesize", _synthesize)
    monkeypatch.setattr(
        litellm_service_module,
        "resolve_credentials",
        lambda *args, **kwargs: CredentialResolution(
            kwargs={"api_key": "el-key", "api_base": "https://api.elevenlabs.io/v1"}
        ),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            litellm_service.synthesize(
                "elevenlabs",
                "eleven_multilingual_v2",
                input="Hello there",
                voice="voice-1",
                credential_name="my-key",
                user=_user(),
            )
        )

    assert error.value.status_code == 502
    assert "Invalid API key [hidden]" in error.value.detail


def test_synthesize_returns_base64_of_transport_bytes(monkeypatch):
    captured: dict = {}

    async def _synthesize(
        provider,
        model,
        *,
        input,
        voice,
        speed=1.0,
        credential_name=None,
        user,
    ):
        captured.update(
            {
                "provider": provider,
                "model": model,
                "input": input,
                "voice": voice,
                "speed": speed,
                "credential_name": credential_name,
                "user": user,
            }
        )
        return FIXED_AUDIO

    monkeypatch.setattr(litellm_service, "synthesize", _synthesize)

    user = _user()
    request = _byok_request()
    response = asyncio.run(LiteLLMTTSProvider().synthesize(request, user))

    assert response.output == base64.b64encode(FIXED_AUDIO).decode("utf-8")
    assert response.status == "completed"
    assert response.provider == "openai"
    assert response.model == "tts-1"
    assert response.credential_name == "preview-credential"
    assert response.token_count == len("Hello there")
    assert captured == {
        "provider": "openai",
        "model": "tts-1",
        "input": "Hello there",
        "voice": "alloy",
        "speed": 1.25,
        "credential_name": "preview-credential",
        "user": user,
    }


def test_googlegemini_alias_is_normalized_for_gemini_tts(monkeypatch):
    captured: dict = {}

    async def _synthesize(provider, model, **kwargs):
        captured.update({"provider": provider, "model": model})
        return FIXED_AUDIO

    monkeypatch.setattr(litellm_service, "synthesize", _synthesize)

    request = _byok_request(
        provider="googlegemini",
        model="gemini/gemini-3.8-flash-tts",
    )
    response = asyncio.run(LiteLLMTTSProvider().synthesize(request, _user()))

    assert response.provider == "gemini"
    assert captured == {
        "provider": "gemini",
        "model": "gemini/gemini-3.8-flash-tts",
    }


def test_gemini_voice_name_is_capitalized(monkeypatch):
    captured: dict = {}

    async def _synthesize(provider, model, **kwargs):
        captured.update(kwargs)
        return FIXED_AUDIO

    monkeypatch.setattr(litellm_service, "synthesize", _synthesize)

    request = _byok_request(
        provider="googlegemini",
        model="gemini/gemini-3.8-flash-tts",
        voice_id="journey",
    )
    asyncio.run(LiteLLMTTSProvider().synthesize(request, _user()))

    assert captured["voice"] == "Journey"


def test_gemini_voice_name_keeps_its_hyphenated_suffix(monkeypatch):
    captured: dict = {}

    async def _synthesize(provider, model, **kwargs):
        captured.update(kwargs)
        return FIXED_AUDIO

    monkeypatch.setattr(litellm_service, "synthesize", _synthesize)

    request = _byok_request(
        provider="googlegemini",
        model="gemini/gemini-3.8-flash-tts",
        voice_id="en-us-journey-f",
    )
    asyncio.run(LiteLLMTTSProvider().synthesize(request, _user()))

    assert captured["voice"] == "En-us-journey-f"


def test_provider_http_exception_propagates(monkeypatch):
    async def _synthesize(*args, **kwargs):
        raise HTTPException(status_code=400, detail="Unsupported model for preview.")

    monkeypatch.setattr(litellm_service, "synthesize", _synthesize)

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMTTSProvider().synthesize(_byok_request(), _user()))

    assert error.value.status_code == 400
    assert error.value.detail == "Unsupported model for preview."


def test_platform_credit_preflight_runs_once_per_provider(monkeypatch):
    checks: list[str] = []

    def _check(credential_name, provider, token):
        checks.append(provider)

    async def _synthesize(*args, **kwargs):
        return FIXED_AUDIO

    monkeypatch.setattr(tts_provider, "check_sufficient_credits", _check)
    monkeypatch.setattr(tts_provider, "post_credit_usage", lambda *args: None)
    monkeypatch.setattr(litellm_service, "synthesize", _synthesize)

    provider = LiteLLMTTSProvider()
    request = _byok_request(credential_name=None, model="gpt-4o")
    user = _user()

    async def run():
        await provider.synthesize(request, user)
        await provider.synthesize(request, user)

    asyncio.run(run())
    asyncio.run(LiteLLMTTSProvider().synthesize(request, user))

    assert checks == ["openai", "openai"]


def test_route_trims_credential_name_and_returns_provider_output(monkeypatch):
    captured: dict = {}

    async def _synthesize(self, req, user):
        captured["credential_name"] = req.credential_name
        captured["user"] = user
        return TTSResponse(
            provider=req.provider,
            model=req.model,
            output="QUJD",
            status="completed",
            credential_name=req.credential_name,
        )

    monkeypatch.setattr(LiteLLMTTSProvider, "synthesize", _synthesize)

    app = FastAPI()
    app.include_router(tts_routes.router)

    with TestClient(app) as client:
        client.cookies.set("AccessToken", _access_token())
        response = client.post(
            PATH,
            json={
                "provider": "openai",
                "model": "tts-1",
                "input": "Hello there",
                "credential_name": "  padded  ",
            },
        )

    assert response.status_code == 200
    assert captured["credential_name"] == "padded"
    body = response.json()
    assert body["output"] == "QUJD"
    assert body["status"] == "completed"
    assert body["credential_name"] == "padded"


# ---------------------------------------------------------------------------
# Streaming endpoint
# ---------------------------------------------------------------------------


def _stream_body(**overrides) -> dict:
    body = {
        "provider": "elevenlabs",
        "model": "eleven_multilingual_v2",
        "input": "Hello there",
        "voice_id": "voice-1",
    }
    body.update(overrides)
    return body


def test_stream_endpoint_returns_pcm_and_headers(monkeypatch):
    audio = b"\x00\x01\x02\x03"

    async def _stream(self, req, user):
        yield audio[:2]
        yield audio[2:]

    monkeypatch.setattr(LiteLLMTTSProvider, "stream_synthesize", _stream)

    app = FastAPI()
    app.include_router(tts_routes.router)

    with TestClient(app) as client:
        client.cookies.set("AccessToken", _access_token())
        response = client.post(STREAM_PATH, json=_stream_body())

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/pcm"
    assert response.headers["x-audio-format"] == "pcm_s16le"
    assert response.headers["x-sample-rate"] == "24000"
    assert response.headers["x-channels"] == "1"
    assert response.headers["cache-control"] == "no-store"
    assert response.content == audio


def test_stream_endpoint_requires_auth():
    app = FastAPI()
    app.include_router(tts_routes.router)

    with TestClient(app) as client:
        response = client.post(STREAM_PATH, json=_stream_body())

    assert response.status_code == 401


def test_stream_endpoint_returns_502_before_first_chunk(monkeypatch):
    async def _stream(self, req, user):
        raise RuntimeError("provider is down")
        yield b""

    monkeypatch.setattr(LiteLLMTTSProvider, "stream_synthesize", _stream)

    app = FastAPI()
    app.include_router(tts_routes.router)

    with TestClient(app) as client:
        client.cookies.set("AccessToken", _access_token())
        response = client.post(STREAM_PATH, json=_stream_body())

    assert response.status_code == 502
    assert response.json()["detail"] == "Streaming text-to-speech synthesis failed."


def test_stream_endpoint_trims_credential_name(monkeypatch):
    captured: dict = {}

    async def _stream(self, req, user):
        captured["credential_name"] = req.credential_name
        yield b"\x00\x01"

    monkeypatch.setattr(LiteLLMTTSProvider, "stream_synthesize", _stream)

    app = FastAPI()
    app.include_router(tts_routes.router)

    with TestClient(app) as client:
        client.cookies.set("AccessToken", _access_token())
        response = client.post(
            STREAM_PATH,
            json=_stream_body(credential_name="  padded  "),
        )

    assert response.status_code == 200
    assert captured["credential_name"] == "padded"


# ---------------------------------------------------------------------------
# ElevenLabs streaming provider
# ---------------------------------------------------------------------------


def _platform_credentials(api_base: str | None = None) -> CredentialResolution:
    return CredentialResolution(kwargs={"api_key": "el-key", "api_base": api_base})


def _elevenlabs_stream_request(**overrides) -> TTSRequest:
    fields = {
        "provider": "elevenlabs",
        "model": "eleven_multilingual_v2",
        "input": "Call the API.",
        "voice_id": "voice-1",
        "speed": 1.25,
        "pronunciations": [PronunciationEntry(term="API", pronunciation="A P I")],
    }
    fields.update(overrides)
    return TTSRequest(**fields)


def _collect_stream(monkeypatch, handler, request: TTSRequest | None = None):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(tts_provider, "async_httpx_client", lambda: client)

    async def scenario():
        try:
            provider = LiteLLMTTSProvider()
            chunks = [
                chunk
                async for chunk in provider.stream_synthesize(
                    request or _elevenlabs_stream_request(),
                    _user(),
                )
            ]
            await drain_usage_posts(5)
            return chunks
        finally:
            await client.aclose()

    return asyncio.run(scenario())


def test_elevenlabs_stream_builds_the_stream_url_and_pcm_format(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["params"] = dict(request.url.params)
        captured["headers"] = dict(request.headers)
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, content=b"\x00\x01\x02\x03")

    monkeypatch.setattr(tts_provider, "check_sufficient_credits", lambda *args: None)
    monkeypatch.setattr(tts_provider, "post_credit_usage", lambda *args: None)
    monkeypatch.setattr(
        tts_provider,
        "resolve_credentials",
        lambda provider, credential_name, user, **_kwargs: _platform_credentials(
            "https://api.elevenlabs.io"
        ),
    )

    chunks = _collect_stream(monkeypatch, handler)

    assert b"".join(chunks) == b"\x00\x01\x02\x03"
    assert captured["url"] == (
        "https://api.elevenlabs.io/v1/text-to-speech/voice-1/stream"
        "?output_format=pcm_24000"
    )
    assert captured["headers"]["xi-api-key"] == "el-key"
    assert captured["params"]["output_format"] == STREAM_OUTPUT_FORMAT
    assert captured["json"] == {
        "text": "Call the A P I.",
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"speed": 1.25},
    }


def test_elevenlabs_stream_strips_the_catalog_prefix_from_a_byok_model(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, content=b"\x00\x01")

    monkeypatch.setattr(
        tts_provider,
        "resolve_credential_name",
        lambda name, user, **_kwargs: "My ElevenLabs",
    )
    monkeypatch.setattr(
        tts_provider,
        "resolve_credentials",
        lambda *args, **kwargs: CredentialResolution(
            kwargs={"api_key": "el-key", "api_base": "https://api.elevenlabs.io"}
        ),
    )

    chunks = _collect_stream(
        monkeypatch,
        handler,
        _elevenlabs_stream_request(
            model="elevenlabs/eleven_multilingual_v2",
            credential_name="my-elevenlabs",
        ),
    )

    assert b"".join(chunks) == b"\x00\x01"
    assert captured["json"]["model_id"] == "eleven_multilingual_v2"


def test_elevenlabs_stream_accepts_a_vault_base_ending_in_v1(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, content=b"\x00\x01")

    monkeypatch.setattr(tts_provider, "check_sufficient_credits", lambda *args: None)
    monkeypatch.setattr(tts_provider, "post_credit_usage", lambda *args: None)
    monkeypatch.setattr(
        tts_provider,
        "resolve_credentials",
        lambda provider, credential_name, user, **_kwargs: _platform_credentials(
            "https://customer.example.com/v1"
        ),
    )

    chunks = _collect_stream(monkeypatch, handler)

    assert b"".join(chunks) == b"\x00\x01"
    assert captured["url"] == (
        "https://customer.example.com/v1/text-to-speech/voice-1/stream"
        "?output_format=pcm_24000"
    )


def test_elevenlabs_stream_yields_audio_before_the_reply_ends(monkeypatch):
    async def scenario():
        release = asyncio.Event()

        async def body():
            yield b"\x00\x01"
            await release.wait()
            yield b"\x00\x02"

        client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body()))
        )
        monkeypatch.setattr(tts_provider, "async_httpx_client", lambda: client)
        monkeypatch.setattr(tts_provider, "check_sufficient_credits", lambda *args: None)
        monkeypatch.setattr(tts_provider, "post_credit_usage", lambda *args: None)
        monkeypatch.setattr(
            tts_provider,
            "resolve_credentials",
            lambda provider, credential_name, user, **_kwargs: _platform_credentials(),
        )
        try:
            stream = LiteLLMTTSProvider().stream_synthesize(
                _elevenlabs_stream_request(), _user()
            )
            first = await asyncio.wait_for(anext(stream), 5)
            release.set()
            rest = [chunk async for chunk in stream]
            await drain_usage_posts(5)
            return first, rest
        finally:
            await client.aclose()

    assert asyncio.run(scenario()) == (b"\x00\x01", [b"\x00\x02"])


def _failed_elevenlabs_stream(monkeypatch, handler):
    key = ELEVENLABS_SECRET
    logged: list[str] = []
    usage: list[tuple] = []
    requests: list[httpx.Request] = []

    def count(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(count))
    monkeypatch.setattr(tts_provider, "async_httpx_client", lambda: client)
    monkeypatch.setattr(tts_provider.logger, "error", lambda message, *_args: logged.append(str(message)))
    monkeypatch.setattr(tts_provider, "check_sufficient_credits", lambda *args: None)
    monkeypatch.setattr(
        tts_provider,
        "post_credit_usage",
        lambda *args: usage.append(args),
    )
    monkeypatch.setattr(
        tts_provider,
        "resolve_credentials",
        lambda provider, credential_name, user, **_kwargs: CredentialResolution(
            kwargs={"api_key": key, "api_base": "https://api.elevenlabs.io/v1"}
        ),
    )

    async def scenario():
        try:
            try:
                async for _chunk in LiteLLMTTSProvider().stream_synthesize(
                    _elevenlabs_stream_request(), _user()
                ):
                    pass
            except HTTPException as error:
                await drain_usage_posts(5)
                return error
            raise AssertionError("the failing stream must raise an HTTPException")
        finally:
            await client.aclose()

    return asyncio.run(scenario()), logged, usage, requests, key


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (
            401,
            {"detail": {"message": f"Invalid API key provided: {ELEVENLABS_SECRET}"}},
            "Invalid API key provided",
        ),
        (429, {"detail": "Rate limit reached"}, "Rate limit reached"),
        (500, f"<html>internal page {ELEVENLABS_SECRET}</html>", "Error code: 500"),
    ],
)
def test_elevenlabs_stream_error_is_safe_unbilled_and_not_retried(
    monkeypatch, status, body, reason
):
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body)

    error, logged, usage, requests, key = _failed_elevenlabs_stream(monkeypatch, handler)

    assert error.status_code == 502
    assert reason in error.detail
    assert key not in error.detail
    assert key not in "".join(logged)
    assert key not in "".join(traceback.format_exception(error))
    assert key not in "".join(traceback.format_exception(error.__context__) if error.__context__ else ())
    assert "internal page" not in error.detail + "".join(logged)
    assert usage == []
    assert len(requests) == 1
    assert requests[0].url.path == "/v1/text-to-speech/voice-1/stream"


def _openai_stream_request(**overrides) -> TTSRequest:
    fields = {
        "provider": "openai",
        "model": "gpt-4o-mini-tts",
        "credential_name": "my-openai",
        "input": "Call the API.",
        "voice_id": "ballad",
        "speed": 1.1,
        "pronunciations": [PronunciationEntry(term="API", pronunciation="A P I")],
    }
    fields.update(overrides)
    return TTSRequest(**fields)


def _stub_openai_stream(
    monkeypatch,
    handler,
    api_base: str | None = None,
    usage: list | None = None,
) -> httpx.AsyncClient:
    monkeypatch.setattr(tts_provider, "resolve_credential_name", lambda name, user, **_kwargs: "My OpenAI")
    monkeypatch.setattr(tts_provider, "get_credit_service_type", lambda *args: "service")
    monkeypatch.setattr(
        tts_provider,
        "post_byok_usage",
        lambda provider, entries, token: usage.append((provider, entries)) if usage is not None else None,
    )
    monkeypatch.setattr(
        tts_provider,
        "resolve_credentials",
        lambda provider, credential_name, user, **_kwargs: CredentialResolution(
            kwargs={"api_key": "oa-key", "api_base": api_base}
        ),
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(tts_provider, "async_httpx_client", lambda: client)
    return client


def _collect_openai_stream(
    monkeypatch,
    handler,
    api_base: str | None = None,
    usage: list | None = None,
):
    client = _stub_openai_stream(monkeypatch, handler, api_base, usage)

    async def scenario():
        try:
            provider = LiteLLMTTSProvider()
            return [
                chunk
                async for chunk in provider.stream_synthesize(_openai_stream_request(), _user())
            ]
        finally:
            await drain_usage_posts(5)
            await client.aclose()

    return asyncio.run(scenario())


def _failed_openai_stream(monkeypatch, handler) -> tuple[str, list, list]:
    """Return the error detail, the logged errors and the usage posts of a failing stream."""

    logged: list[str] = []
    usage: list[tuple] = []
    monkeypatch.setattr(tts_provider.logger, "error", lambda message, *_args: logged.append(str(message)))
    with pytest.raises(HTTPException) as error:
        _collect_openai_stream(monkeypatch, handler, "https://customer.example.com/v1", usage)
    assert error.value.status_code == 502
    assert logged
    assert "oa-key" not in error.value.detail + "".join(logged)
    assert "oa-key" not in "".join(traceback.format_exception(error.value))
    return error.value.detail, logged, usage


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (401, b'{"error": {"message": "Incorrect API key provided: oa-key"}}', "Incorrect API key provided"),
        (429, b'{"error": {"message": "Rate limit reached"}}', "Rate limit reached"),
        (500, b"<html>internal page oa-key</html>", "Error code: 500"),
        # OpenAI echoes a masked key, which makes redaction hide the whole message.
        (401, b'{"error": {"message": "Incorrect API key provided: oa-***ey."}}', "Error code: 401"),
    ],
)
def test_openai_stream_error_gives_the_reason_without_key_or_reply_body(monkeypatch, status, body, reason):
    detail, logged, usage = _failed_openai_stream(
        monkeypatch, lambda request: httpx.Response(status, content=body)
    )

    assert reason in detail
    assert "internal page" not in detail + "".join(logged)
    assert usage == []


def test_openai_stream_unreachable_address_is_readable_and_unbilled(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to oa-key", request=request)

    detail, _logged, usage = _failed_openai_stream(monkeypatch, handler)

    assert "Connection error" in detail
    assert usage == []


def test_openai_stream_cut_after_audio_is_cleaned_and_billed_once(monkeypatch):
    async def body():
        yield b"\x00\x01"
        raise httpx.RemoteProtocolError("illegal chunk header: oa-key")

    _detail, _logged, usage = _failed_openai_stream(
        monkeypatch, lambda request: httpx.Response(200, content=body())
    )

    assert len(usage) == 1


def test_openai_stream_keeps_its_time_limits_and_sends_no_platform_identifiers(monkeypatch):
    captured: dict = {}
    monkeypatch.setenv("OPENAI_ORG_ID", "org-platform")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-platform")

    def handler(request: httpx.Request) -> httpx.Response:
        captured["timeout"] = request.extensions["timeout"]
        captured["headers"] = dict(request.headers)
        return httpx.Response(200, content=b"\x00\x01")

    _collect_openai_stream(monkeypatch, handler, "https://customer.example.com/v1")

    assert captured["timeout"] == {"connect": 5.0, "read": 30.0, "write": 30.0, "pool": 30.0}
    assert "openai-organization" not in captured["headers"]
    assert "openai-project" not in captured["headers"]


def test_openai_stream_yields_audio_before_the_reply_ends(monkeypatch):
    async def scenario():
        release = asyncio.Event()

        async def body():
            yield b"\x00\x01"
            await release.wait()
            yield b"\x00\x02"

        client = _stub_openai_stream(monkeypatch, lambda request: httpx.Response(200, content=body()))
        try:
            stream = LiteLLMTTSProvider().stream_synthesize(_openai_stream_request(), _user())
            first = await asyncio.wait_for(anext(stream), 5)
            release.set()
            rest = [chunk async for chunk in stream]
            await drain_usage_posts(5)
            return first, rest
        finally:
            await client.aclose()

    assert asyncio.run(scenario()) == (b"\x00\x01", [b"\x00\x02"])


@pytest.mark.parametrize(("provider", "model"), [("openai", "gpt-4o-mini-tts"), ("elevenlabs", "eleven_multilingual_v2")])
def test_interrupting_a_sentence_closes_the_provider_reply_at_once(monkeypatch, provider, model):
    class _Reply(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            yield b"\x00\x01"
            yield b"\x00\x02"

        async def aclose(self):
            self.closed = True

    reply = _Reply()

    async def scenario():
        client = _stub_openai_stream(monkeypatch, lambda request: httpx.Response(200, stream=reply))
        try:
            request = _openai_stream_request(provider=provider, model=model)
            stream = LiteLLMTTSProvider().stream_synthesize(request, _user())
            await anext(stream)
            await stream.aclose()
            closed_at_once = reply.closed
            await drain_usage_posts(5)
            return closed_at_once
        finally:
            await client.aclose()

    assert asyncio.run(scenario()) is True


def test_openai_stream_asks_for_raw_pcm_on_the_audio_speech_endpoint(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["authorization"]
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, content=b"\x00\x01\x02\x03")

    chunks = _collect_openai_stream(monkeypatch, handler, "https://api.openai.com/v1/")

    assert b"".join(chunks) == b"\x00\x01\x02\x03"
    assert captured["url"] == "https://api.openai.com/v1/audio/speech"
    assert captured["authorization"] == "Bearer oa-key"
    assert captured["json"] == {
        "model": "gpt-4o-mini-tts",
        "input": "Call the A P I.",
        "voice": "ballad",
        "speed": 1.1,
        "response_format": "pcm",
    }


def test_openai_stream_bills_the_callers_own_key_once(monkeypatch):
    usage: list[tuple] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\x00\x01\x02\x03")

    _collect_openai_stream(monkeypatch, handler, usage=usage)

    assert len(usage) == 1
    assert usage[0][0] == "openai"


def test_openai_stream_defaults_to_the_platform_openai_url(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, content=b"\x00\x01")

    monkeypatch.setattr(tts_provider.settings, "OPENAI_API_URL", "https://api.openai.com/v1")
    _collect_openai_stream(monkeypatch, handler)

    assert captured["url"] == "https://api.openai.com/v1/audio/speech"


def test_openai_stream_redirect_is_a_readable_error_and_never_followed(monkeypatch):
    requests: list[str] = []
    usage: list[tuple] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://target.example.com/audio/speech"})

    with pytest.raises(HTTPException) as error:
        _collect_openai_stream(monkeypatch, handler, "https://customer.example.com/v1", usage)

    assert error.value.status_code == 502
    assert "307" in error.value.detail
    assert requests == ["https://customer.example.com/v1/audio/speech"]
    assert usage == []


@pytest.mark.parametrize("signature", [b"ID3\x04\x00", b"RIFF$\x00", b"OggS\x00", b"fLaC\x00"])
def test_openai_stream_refuses_encoded_audio_before_billing(monkeypatch, signature):
    usage: list[tuple] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=signature + b"\x00" * 64)

    with pytest.raises(HTTPException) as error:
        _collect_openai_stream(monkeypatch, handler, usage=usage)

    assert error.value.status_code == 502
    assert usage == []


def test_stream_bills_once_on_the_first_chunk(monkeypatch):
    usage: list[tuple] = []

    def _post(request, provider, kind, units, token, space_id=None):
        usage.append((provider, kind, units, space_id))

    async def stream():
        yield b"\x00\x01"
        yield b"\x00\x02"
        yield b"\x00\x03"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=stream())

    monkeypatch.setattr(tts_provider, "check_sufficient_credits", lambda *args: None)
    monkeypatch.setattr(tts_provider, "post_credit_usage", _post)
    monkeypatch.setattr(
        tts_provider,
        "resolve_credentials",
        lambda provider, credential_name, user, **_kwargs: _platform_credentials(),
    )

    chunks = _collect_stream(monkeypatch, handler)
    assert len(chunks) >= 1

    assert len(usage) == 1
    assert usage[0][0] == "elevenlabs"
    assert usage[0][1] == "service"
    assert usage[0][2] == len("Call the API.")


def _gemini_stream_request(**overrides) -> TTSRequest:
    fields = {
        "provider": "googlegemini",
        "model": "gemini-3.8-flash-tts",
        "credential_name": None,
        "input": "Call the API.",
        "voice_id": "zephyr",
        "speed": 1.0,
        "pronunciations": [PronunciationEntry(term="API", pronunciation="A P I")],
    }
    fields.update(overrides)
    return TTSRequest(**fields)


def _collect_gemini_stream(monkeypatch, handler, usage: list | None = None):
    # IMPORTANT NOTE: the curated platform model map has no Gemini TTS entries,
    # so the streaming call is exercised without the platform-model gate.
    monkeypatch.setattr(tts_provider, "validate_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(tts_provider, "check_sufficient_credits", lambda *args: None)
    monkeypatch.setattr(
        tts_provider,
        "post_credit_usage",
        lambda *args: usage.append(args) if usage is not None else None,
    )
    monkeypatch.setattr(
        tts_provider,
        "resolve_credentials",
        lambda provider, credential_name, user, **_kwargs: CredentialResolution(
            kwargs={"api_key": "gem-key"},
            uses_platform_credentials=True,
        ),
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(tts_provider, "async_httpx_client", lambda: client)

    async def scenario():
        try:
            provider = LiteLLMTTSProvider()
            chunks = [
                chunk
                async for chunk in provider.stream_synthesize(
                    _gemini_stream_request(), _user()
                )
            ]
            await drain_usage_posts(5)
            return chunks
        finally:
            await client.aclose()

    return asyncio.run(scenario())


def _gemini_sse(data: bytes) -> bytes:
    event = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "audio/L16;codec=pcm;rate=24000",
                                "data": base64.b64encode(data).decode(),
                            }
                        }
                    ]
                }
            }
        ]
    }
    return f"data: {json.dumps(event)}\r\n\r\n".encode()


def test_gemini_stream_builds_the_sse_url_and_l16_request(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["params"] = dict(request.url.params)
        captured["key"] = request.headers["x-goog-api-key"]
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, content=_gemini_sse(b"\x00\x01\x02\x03"))

    chunks = _collect_gemini_stream(monkeypatch, handler)

    assert b"".join(chunks) == b"\x00\x01\x02\x03"
    assert captured["url"].startswith(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.8-flash-tts:streamGenerateContent"
    )
    assert captured["params"] == {"alt": "sse"}
    assert captured["key"] == "gem-key"
    assert captured["json"]["contents"][0]["parts"][0]["text"] == "Call the A P I."
    config = captured["json"]["generationConfig"]
    assert config["responseModalities"] == ["AUDIO"]
    assert config["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"] == {
        "voiceName": "Zephyr"
    }
    assert config["response_format"] == {"audio": {"mime_type": "AUDIO_L16"}}


def test_gemini_stream_adds_the_api_version_to_a_vault_base():
    call = tts_provider._gemini_stream_call(
        _gemini_stream_request(),
        {"api_base": "https://generativelanguage.googleapis.com"},
        "gem-key",
    )

    assert call.url.startswith(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.8-flash-tts:streamGenerateContent"
    )


@pytest.mark.parametrize(
    "model",
    [
        "gemini/gemini-3.8-flash-tts",
        "googlegemini/gemini-3.8-flash-tts",
        "googleai/gemini-3.8-flash-tts",
    ],
)
def test_gemini_stream_strips_the_litellm_model_prefix(model):
    call = tts_provider._gemini_stream_call(
        _gemini_stream_request(
            provider="googlegemini",
            model=model,
        ),
        {"api_base": "https://generativelanguage.googleapis.com"},
        "gem-key",
    )

    assert call.url.startswith(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.8-flash-tts:streamGenerateContent"
    )


def test_gemini_stream_ignores_events_without_audio(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        body = b'data: {"candidates":[{"content":{"parts":[{"text":"hi"}]}}]}\r\n\r\n'
        return httpx.Response(200, content=body + _gemini_sse(b"\x00\x02"))

    chunks = _collect_gemini_stream(monkeypatch, handler)

    assert b"".join(chunks) == b"\x00\x02"


def test_gemini_stream_raises_on_an_error_event(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        body = b'data: {"error":{"message":"quota exceeded"}}\r\n\r\n'
        return httpx.Response(200, content=body)

    with pytest.raises(HTTPException) as error:
        _collect_gemini_stream(monkeypatch, handler)

    assert "quota exceeded" in error.value.detail


def test_gemini_stream_bills_once_on_the_first_chunk(monkeypatch):
    usage: list[tuple] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=_gemini_sse(b"\x00\x01") + _gemini_sse(b"\x00\x02"))

    _collect_gemini_stream(monkeypatch, handler, usage=usage)

    assert len(usage) == 1
    assert usage[0][1] == "gemini"
    assert usage[0][2] == "service"
    assert usage[0][3] == len("Call the API.")


def test_supports_streaming_for_elevenlabs_openai_and_gemini_38():
    assert supports_streaming("elevenlabs") is True
    assert supports_streaming(" ElevenLabs ") is True
    assert supports_streaming("openai") is True
    assert supports_streaming("googlegemini", "gemini-3.8-flash-tts") is True
    assert supports_streaming("gemini", "gemini-3.8-flash-lite-tts") is True
    assert supports_streaming("googlegemini", "gemini-3.1-flash-tts-preview") is False
    assert supports_streaming("googlegemini") is False


def test_stream_synthesize_rejects_a_provider_without_streaming():
    request = _elevenlabs_stream_request(
        provider="googlegemini",
        model="gemini-2.5-flash-preview-tts",
        credential_name=None,
    )

    async def scenario():
        async for _chunk in LiteLLMTTSProvider().stream_synthesize(request, _user()):
            raise AssertionError("no audio expected")

    with pytest.raises(HTTPException) as error:
        asyncio.run(scenario())

    assert error.value.status_code == 400


def test_stream_format_matches_the_voice_sample_rate():
    from voice_agent.tts_adapter import SAMPLE_RATE

    assert STREAM_OUTPUT_FORMAT == f"pcm_{SAMPLE_RATE}"
