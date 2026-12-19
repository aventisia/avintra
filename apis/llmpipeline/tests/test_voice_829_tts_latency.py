"""#829 L1: a spoken sentence never waits on billing, credentials or credit checks.

The provider is exercised with stubbed HTTP and billing; no network, no vault.
"""

from __future__ import annotations

import asyncio
import threading
import uuid

import httpx
import pytest
from fastapi import HTTPException

from app.features.auth.authenticated_user import User
from app.features.litellm.core import background_usage
from app.features.litellm.core.credentials import CredentialResolution
from app.features.litellm.core.litellm_service import litellm_service
from app.features.litellm.core.schemas import TTSRequest
from app.features.litellm.tts import litellm_tts_provider as tts_provider
from app.features.litellm.tts.litellm_tts_provider import LiteLLMTTSProvider


def _user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="voice-829",
        email="voice-829@example.com",
        roles=["User"],
        tenant_id=uuid.uuid4(),
        access_token="worker-token",
    )


def _request(provider: str = "elevenlabs", **overrides) -> TTSRequest:
    fields = {
        "provider": provider,
        "model": "eleven_multilingual_v2",
        "input": "Hello there.",
        "voice_id": "voice-1",
    }
    fields.update(overrides)
    return TTSRequest(**fields)


class _Counters:
    def __init__(self) -> None:
        self.credit_checks = 0
        self.credential_lookups = 0
        self.usage_posts = 0
        self.usage_started = threading.Event()
        self.release_usage = threading.Event()


@pytest.fixture
def counters(monkeypatch) -> _Counters:
    counted = _Counters()

    def _check(*_args):
        counted.credit_checks += 1

    def _resolve(provider, credential_name, user, **_kwargs):
        counted.credential_lookups += 1
        return CredentialResolution(kwargs={"api_key": "el-key"})

    def _post(*_args, **_kwargs):
        counted.usage_started.set()
        counted.release_usage.wait(5)
        counted.usage_posts += 1

    monkeypatch.setattr(tts_provider, "check_sufficient_credits", _check)
    monkeypatch.setattr(tts_provider, "resolve_credentials", _resolve)
    monkeypatch.setattr(tts_provider, "post_credit_usage", _post)
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"\x00\x01\x02\x03")
        )
    )
    monkeypatch.setattr(tts_provider, "async_httpx_client", lambda: client)
    return counted


async def _speak(provider: LiteLLMTTSProvider, request: TTSRequest, user: User) -> list[bytes]:
    return [chunk async for chunk in provider.stream_synthesize(request, user)]


def test_first_chunk_arrives_before_the_billing_post_finishes(counters):
    async def scenario():
        provider = LiteLLMTTSProvider()
        stream = provider.stream_synthesize(_request(), _user())
        first = await anext(stream)
        assert first
        assert counters.usage_posts == 0
        counters.release_usage.set()
        async for _chunk in stream:
            pass
        await background_usage.drain_usage_posts(5)

    asyncio.run(scenario())

    assert counters.usage_posts == 1


def test_non_streaming_sentence_returns_before_its_usage_is_posted(monkeypatch, counters):
    async def _synthesize(*_args, **_kwargs):
        return b"audio"

    monkeypatch.setattr(litellm_service, "synthesize", _synthesize)
    monkeypatch.setattr(tts_provider, "validate_provider", lambda *a: None)
    monkeypatch.setattr(tts_provider, "validate_model", lambda *a: None)

    async def scenario():
        provider = LiteLLMTTSProvider()
        response = await provider.synthesize(_request("openai"), _user())
        assert response.status == "completed"
        assert counters.usage_posts == 0
        counters.release_usage.set()
        await background_usage.drain_usage_posts(5)

    asyncio.run(scenario())

    assert counters.usage_posts == 1


def test_credit_check_and_credential_lookup_run_once_per_call(counters):
    counters.release_usage.set()
    user = _user()

    async def scenario():
        provider = LiteLLMTTSProvider()
        for _ in range(3):
            await _speak(provider, _request(), user)
        await background_usage.drain_usage_posts(5)

    asyncio.run(scenario())

    assert counters.credit_checks == 1
    assert counters.credential_lookups == 1
    assert counters.usage_posts == 3


def test_warm_up_moves_the_credit_check_and_lookup_before_the_first_sentence(counters):
    counters.release_usage.set()
    user = _user()

    async def scenario():
        provider = LiteLLMTTSProvider()
        await provider.warm(_request(), user)
        assert counters.credit_checks == 1
        assert counters.credential_lookups == 1
        await _speak(provider, _request(), user)
        await background_usage.drain_usage_posts(5)

    asyncio.run(scenario())

    assert counters.credit_checks == 1
    assert counters.credential_lookups == 1


def test_a_failed_warm_up_leaves_the_real_error_to_the_first_sentence(monkeypatch, counters):
    def _no_credits(*_args):
        raise HTTPException(status_code=400, detail="Insufficient credits.")

    monkeypatch.setattr(tts_provider, "check_sufficient_credits", _no_credits)

    async def scenario():
        provider = LiteLLMTTSProvider()
        await provider.warm(_request(), _user())
        with pytest.raises(HTTPException) as raised:
            await _speak(provider, _request(), _user())
        assert raised.value.status_code == 400

    asyncio.run(scenario())


def test_a_first_sentence_arriving_during_the_warm_up_shares_its_lookups(monkeypatch, counters):
    counters.release_usage.set()
    release_lookups = threading.Event()
    user = _user()

    def _slow_check(*_args):
        release_lookups.wait(5)
        counters.credit_checks += 1

    def _slow_resolve(provider, credential_name, user, **_kwargs):
        release_lookups.wait(5)
        counters.credential_lookups += 1
        return CredentialResolution(kwargs={"api_key": "el-key"})

    monkeypatch.setattr(tts_provider, "check_sufficient_credits", _slow_check)
    monkeypatch.setattr(tts_provider, "resolve_credentials", _slow_resolve)

    async def scenario():
        provider = LiteLLMTTSProvider()
        warm_up = asyncio.create_task(provider.warm(_request(), user))
        await asyncio.sleep(0.05)
        sentence = asyncio.create_task(_speak(provider, _request(), user))
        await asyncio.sleep(0.05)
        release_lookups.set()
        await warm_up
        await sentence
        await background_usage.drain_usage_posts(5)

    asyncio.run(scenario())

    assert counters.credit_checks == 1
    assert counters.credential_lookups == 1


def test_stream_credentials_are_cached_per_model(monkeypatch):
    calls = []

    def _resolve(provider, credential_name, user, **kwargs):
        calls.append((provider, kwargs.get("model"), kwargs.get("capability")))
        return CredentialResolution(kwargs={"api_key": "el-key"})

    monkeypatch.setattr(tts_provider, "resolve_credentials", _resolve)
    provider = LiteLLMTTSProvider()
    user = _user()

    async def scenario():
        await provider._credentials_for_stream(
            _request(model="eleven_multilingual_v2"), user
        )
        await provider._credentials_for_stream(
            _request(model="eleven_multilingual_v2"), user
        )
        await provider._credentials_for_stream(
            _request(model="eleven_flash_v2"), user
        )

    asyncio.run(scenario())

    assert calls == [
        ("elevenlabs", "eleven_multilingual_v2", "tts"),
        ("elevenlabs", "eleven_flash_v2", "tts"),
    ]


def test_a_failed_credit_check_is_not_remembered(monkeypatch, counters):
    attempts = []

    def _flaky(*_args):
        attempts.append(1)
        if len(attempts) == 1:
            raise HTTPException(status_code=400, detail="Insufficient credits.")

    monkeypatch.setattr(tts_provider, "check_sufficient_credits", _flaky)
    counters.release_usage.set()

    async def scenario():
        provider = LiteLLMTTSProvider()
        with pytest.raises(HTTPException):
            await _speak(provider, _request(), _user())
        await _speak(provider, _request(), _user())
        await background_usage.drain_usage_posts(5)

    asyncio.run(scenario())

    assert len(attempts) == 2
