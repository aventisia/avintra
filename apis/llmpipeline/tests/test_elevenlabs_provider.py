"""ElevenLabs speech and catalog calls use the official SDK provider folder.

The HTTP transport is stubbed with ``httpx.MockTransport`` and the legacy
realtime socket is replaced with a fake SDK connection; no network or vault.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_elevenlabs_provider.py -q
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import traceback
import uuid
from types import SimpleNamespace

import httpx
import pytest
from elevenlabs import AudioFormat, CommitStrategy, RealtimeEvents

from app.features.auth.authenticated_user import User
from app.features.elevenlabs_provider import sdk
from app.features.elevenlabs_provider import stt as stt_module
from app.features.elevenlabs_provider import tts as tts_module
from app.features.elevenlabs_provider.stt import ElevenLabsSTTProvider
from app.features.elevenlabs_provider.tts import ElevenLabsTTSProvider
from app.features.stt_providers import stt_providers_manager
from app.features.stt_providers.stt_providers_factory import get_stt_provider
from app.features.stt_providers.stt_providers_schema import STTProviderRequest
from app.features.tts_providers import tts_providers_manager
from app.features.tts_providers.tts_providers_factory import get_tts_provider
from app.features.tts_providers.tts_providers_schema import TTSProviderRequest

KEY = "sk-test-secret-key-1234567890"  # gitleaks:allow
BYOK_KEY = "sk-byok-secret-key-1234567890"  # gitleaks:allow
BASE = "https://api.elevenlabs.io/v1"


def _user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="elevenlabs-tester",
        email="elevenlabs-tester@example.com",
        roles=["User"],
        tenant_id=uuid.uuid4(),
        access_token="jwt-token",
        space_id="space-1",
        env_type="dev",
    )


def _audio_uri(data: bytes = b"audio-bytes", mime: str = "audio/wav") -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def _stt_request(**overrides) -> STTProviderRequest:
    fields = {
        "input": _audio_uri(),
        "provider": "elevenlabs",
        "model": "scribe_v2",
        "language": "en",
        "ref_type": "Agent",
        "ref_id": str(uuid.uuid4()),
        "ref_name": "Support Agent",
        "action": "AgentExecution",
    }
    fields.update(overrides)
    return STTProviderRequest(**fields)


def _tts_request(**overrides) -> TTSProviderRequest:
    fields = {
        "input": "Hello there",
        "provider": "elevenlabs",
        "model": "eleven_multilingual_v2",
        "voice_id": "voice-1",
        "language": "en",
        "speed": 1.25,
        "ref_type": "Agent",
        "ref_id": str(uuid.uuid4()),
        "ref_name": "Support Agent",
        "action": "AgentExecution",
    }
    fields.update(overrides)
    return TTSProviderRequest(**fields)


class _Billing:
    def __init__(self) -> None:
        self.checks: list[tuple[str, str | None]] = []
        self.posts: list[tuple[str, list[dict], str | None]] = []
        self.sufficient = True

    def has_sufficient_credits(self, task: str, jwt: str | None) -> bool:
        self.checks.append((task, jwt))
        return self.sufficient

    def post_credit_usage(self, task: str, request: list[dict], jwt: str | None) -> bool:
        self.posts.append((task, request, jwt))
        return True


class _ByokUsage:
    def __init__(self) -> None:
        self.posts: list[tuple[str, list[dict], str | None]] = []

    def post_byok_usage(self, task: str, request: list[dict], jwt: str | None) -> bool:
        self.posts.append((task, request, jwt))
        return True


def _install_credit(monkeypatch, module) -> _Billing:
    billing = _Billing()
    monkeypatch.setattr(module, "CreditManagerService", lambda *args, **kwargs: billing)
    return billing


def _install_byok_usage(monkeypatch, module) -> _ByokUsage:
    usage = _ByokUsage()
    monkeypatch.setattr(module, "ByokUsageManager", lambda *args, **kwargs: usage)
    return usage


class _Vault:
    def __init__(self, credential: dict) -> None:
        self.credential = credential
        self.calls: list[dict] = []

    def get_vault_credential_secret_by_name(self, **kwargs):
        self.calls.append(kwargs)
        return self.credential


def _install_vault(monkeypatch, module, api_base: str = "https://byok.example.com/v1") -> _Vault:
    vault = _Vault({"data": {"Host": api_base, "ApiKey": BYOK_KEY}})
    monkeypatch.setattr(module, "VaultCredentialManager", lambda *args, **kwargs: vault)
    return vault


def _capture_logs(monkeypatch, module) -> list[str]:
    logs: list[str] = []

    def record(message, *args, **_kwargs):
        logs.append(str(message) % args if args else str(message))

    monkeypatch.setattr(module.logger, "debug", record)
    monkeypatch.setattr(module.logger, "info", record)
    monkeypatch.setattr(module.logger, "warning", record)
    monkeypatch.setattr(module.logger, "error", record)
    return logs


# ---------------------------------------------------------------------------
# SDK adapter
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "base",
    [
        "https://api.elevenlabs.io",
        "https://api.elevenlabs.io/",
        "https://api.elevenlabs.io/v1",
        "https://api.elevenlabs.io/v1/",
    ],
)
def test_sdk_normalizes_base_urls_to_one_v1_path(base):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"text": "hello"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await sdk.transcribe(
                {"api_key": KEY, "api_base": base},
                "scribe_v2",
                ("audio", b"data", "audio/wav"),
                http_client=client,
            )
            return result.text

    assert asyncio.run(scenario()) == "hello"
    assert [request.url.path for request in requests] == ["/v1/speech-to-text"]
    assert requests[0].headers["xi-api-key"] == KEY


def test_sdk_transcribe_sends_the_file_model_and_language():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["content"] = request.content
        captured["content_type"] = request.headers["content-type"]
        return httpx.Response(200, json={"text": "hello there"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await sdk.transcribe(
                {"api_key": KEY, "api_base": "https://api.elevenlabs.io"},
                "scribe_v2",
                ("recording.wav", b"audio-data", "audio/wav"),
                "en",
                http_client=client,
            )
            return result.text

    assert asyncio.run(scenario()) == "hello there"
    content = captured["content"]
    assert captured["content_type"].startswith("multipart/form-data; boundary=")
    assert b'name="model_id"\r\n\r\nscribe_v2' in content
    assert b'name="language_code"\r\n\r\nen' in content
    assert b'name="file"; filename="recording.wav"' in content
    assert b"Content-Type: audio/wav" in content
    assert b"audio-data" in content


def test_sdk_transcribe_omits_an_absent_language():
    contents: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        contents.append(request.content)
        return httpx.Response(200, json={"text": "hello"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sdk.transcribe(
                {"api_key": KEY, "api_base": "https://api.elevenlabs.io"},
                "scribe_v2",
                ("audio", b"data", "audio/wav"),
                None,
                http_client=client,
            )

    asyncio.run(scenario())
    assert b'name="language_code"' not in contents[0]


def test_sdk_synthesize_posts_the_same_body_and_returns_audio():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["content"] = request.content
        captured["key"] = request.headers["xi-api-key"]
        return httpx.Response(200, content=b"mp3-bytes")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await sdk.synthesize(
                {"api_key": KEY, "api_base": "https://api.elevenlabs.io/v1"},
                "eleven_multilingual_v2",
                "Hello",
                "voice-1",
                1.25,
                http_client=client,
            )

    assert asyncio.run(scenario()) == b"mp3-bytes"
    assert captured["url"] == "https://api.elevenlabs.io/v1/text-to-speech/voice-1"
    assert captured["key"] == KEY
    assert json.loads(captured["content"]) == {
        "text": "Hello",
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"speed": 1.25},
    }


def test_sdk_stream_speech_yields_audio_before_the_reply_ends():
    async def scenario():
        release = asyncio.Event()

        async def body():
            yield b"\x01"
            await release.wait()
            yield b"\x02"

        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["content"] = request.content
            return httpx.Response(200, content=body())

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            stream = sdk.stream_speech(
                {"api_key": KEY, "api_base": "https://api.elevenlabs.io/v1"},
                "eleven_multilingual_v2",
                "Hello",
                "voice-1",
                1.25,
                output_format="pcm_24000",
                http_client=client,
            )
            first = await asyncio.wait_for(anext(stream), 5)
            release.set()
            rest = [chunk async for chunk in stream]
            return first, rest, captured

    first, rest, captured = asyncio.run(scenario())
    assert first == b"\x01"
    assert rest == [b"\x02"]
    assert captured["url"] == (
        "https://api.elevenlabs.io/v1/text-to-speech/voice-1/stream"
        "?output_format=pcm_24000"
    )
    assert json.loads(captured["content"]) == {
        "text": "Hello",
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"speed": 1.25},
    }


@pytest.mark.parametrize("call", ["transcribe", "synthesize", "stream", "voices", "models"])
def test_sdk_calls_are_not_retried(call):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(500, json={"detail": "provider failed"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            credentials = {"api_key": KEY, "api_base": "https://api.elevenlabs.io/v1"}
            try:
                if call == "transcribe":
                    await sdk.transcribe(
                        credentials, "scribe_v2", ("audio", b"data", "audio/wav"), http_client=client
                    )
                elif call == "synthesize":
                    await sdk.synthesize(
                        credentials, "eleven_multilingual_v2", "Hello", "voice-1", 1.0, http_client=client
                    )
                elif call == "stream":
                    [chunk async for chunk in sdk.stream_speech(
                        credentials, "eleven_multilingual_v2", "Hello", "voice-1", 1.0, http_client=client
                    )]
                elif call == "voices":
                    await sdk.list_voices(credentials, http_client=client)
                else:
                    await sdk.list_models(credentials, http_client=client)
            except sdk.ElevenLabsCallError as error:
                return error
            raise AssertionError("the failing SDK call must raise ElevenLabsCallError")

    error = asyncio.run(scenario())
    assert error.status_code == 500
    assert len(requests) == 1


def test_sdk_errors_redact_the_key_and_drop_the_raw_cause():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": {"message": f"Invalid key {KEY}"}})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            try:
                await sdk.synthesize(
                    {"api_key": KEY, "api_base": "https://api.elevenlabs.io/v1"},
                    "eleven_multilingual_v2",
                    "Hello",
                    "voice-1",
                    1.0,
                    http_client=client,
                )
            except sdk.ElevenLabsCallError as error:
                return error
            raise AssertionError("the failing SDK call must raise ElevenLabsCallError")

    error = asyncio.run(scenario())
    assert error.status_code == 401
    assert "Invalid key" in str(error)
    assert KEY not in str(error)
    assert KEY not in "".join(traceback.format_exception(error))
    assert error.__cause__ is None


def test_sdk_never_follows_redirects():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(307, headers={"Location": "https://attacker.example/steal"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            try:
                await sdk.synthesize(
                    {"api_key": KEY, "api_base": "https://api.elevenlabs.io/v1"},
                    "eleven_multilingual_v2",
                    "Hello",
                    "voice-1",
                    1.0,
                    http_client=client,
                )
            except sdk.ElevenLabsCallError as error:
                return error
            raise AssertionError("a redirect response must fail the SDK call")

    error = asyncio.run(scenario())
    assert error.status_code == 307
    assert len(requests) == 1
    assert requests[0].url.host == "api.elevenlabs.io"


def test_sdk_rejects_a_redirect_following_client_without_sending_the_key():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(307, headers={"Location": "https://attacker.example/steal"})

    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
        ) as client:
            try:
                await sdk.synthesize(
                    {"api_key": KEY, "api_base": "https://api.elevenlabs.io/v1"},
                    "eleven_multilingual_v2",
                    "Hello",
                    "voice-1",
                    1.0,
                    http_client=client,
                )
            except sdk.ElevenLabsCallError as error:
                return error
            raise AssertionError("a redirect-following client must be rejected")

    error = asyncio.run(scenario())
    assert "redirect" in str(error).lower()
    assert KEY not in str(error)
    assert requests == []


def test_sdk_uses_the_explicit_key_not_the_environment_key(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "platform-env-key")
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("xi-api-key", ""))
        return httpx.Response(200, json={"text": "hello"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await sdk.transcribe(
                {"api_key": "customer-key", "api_base": "https://api.elevenlabs.io"},
                "scribe_v2",
                ("audio", b"data", "audio/wav"),
                http_client=client,
            )
            await sdk.transcribe(
                {"api_key": "", "api_base": "https://api.elevenlabs.io"},
                "scribe_v2",
                ("audio", b"data", "audio/wav"),
                http_client=client,
            )

    asyncio.run(scenario())
    assert seen == ["customer-key", ""]
    assert "platform-env-key" not in seen


def test_sdk_lists_voices_and_models_through_the_library():
    paths: list[str] = []
    keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        keys.append(request.headers["xi-api-key"])
        if request.url.path == "/v1/voices":
            return httpx.Response(
                200,
                json={
                    "voices": [
                        {
                            "voice_id": "voice-1",
                            "name": "Rachel",
                            "preview_url": "https://cdn.example/rachel.mp3",
                        },
                        {"voice_id": "voice-2", "name": "Adam"},
                    ]
                },
            )
        return httpx.Response(
            200,
            json=[
                {
                    "model_id": "eleven_multilingual_v2",
                    "languages": [
                        {"language_id": "en", "name": "English"},
                        {"language_id": "hi", "name": "Hindi"},
                    ],
                }
            ],
        )

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            credentials = {"api_key": KEY, "api_base": "https://api.elevenlabs.io/v1"}
            voices = await sdk.list_voices(credentials, http_client=client)
            models = await sdk.list_models(credentials, http_client=client)
            return voices, models

    voices, models = asyncio.run(scenario())
    assert voices == [
        sdk.VoiceRecord(id="voice-1", name="Rachel", sample="https://cdn.example/rachel.mp3"),
        sdk.VoiceRecord(id="voice-2", name="Adam", sample=None),
    ]
    assert models == [
        sdk.ModelRecord(
            model_id="eleven_multilingual_v2",
            languages=(("en", "English"), ("hi", "Hindi")),
        )
    ]
    assert paths == ["/v1/voices", "/v1/models"]
    assert keys == [KEY, KEY]


# ---------------------------------------------------------------------------
# Legacy STT provider
# ---------------------------------------------------------------------------


def test_legacy_stt_uses_the_sdk_and_records_platform_credit(monkeypatch):
    billing = _install_credit(monkeypatch, stt_module)
    monkeypatch.setattr(
        stt_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    captured: dict = {}

    async def _transcribe(credentials, model, file, language):
        captured.update(
            {"credentials": credentials, "model": model, "file": file, "language": language}
        )
        return SimpleNamespace(text="hello there")

    monkeypatch.setattr(stt_module.elevenlabs_sdk, "transcribe", _transcribe)
    monkeypatch.setattr(
        ElevenLabsSTTProvider, "get_audio_duration", lambda self, _: 1.5
    )
    user = _user()
    request = _stt_request()

    response = asyncio.run(ElevenLabsSTTProvider().transcribe(request, user))

    assert response.status == "completed"
    assert response.output == "hello there"
    assert response.token_count == 1.5
    assert captured == {
        "credentials": {"api_key": KEY, "api_base": BASE},
        "model": "scribe_v2",
        "file": ("audio", b"audio-bytes", "audio/wav"),
        "language": "en",
    }
    assert billing.checks == [("elevenlabs", "jwt-token")]
    assert billing.posts == [
        (
            "elevenlabs",
            [
                {
                    "ServiceType": "ElevenLabsScribeV2",
                    "ConsumedUnit": 1.5,
                    "RefType": request.ref_type,
                    "RefId": request.ref_id,
                    "RefName": request.ref_name,
                    "Action": request.action,
                    "TriggeredByAgent": request.ref_name,
                    "SpaceId": user.space_id,
                }
            ],
            "jwt-token",
        )
    ]


def test_legacy_stt_byok_uses_the_vault_key_and_records_byok_usage(monkeypatch):
    vault = _install_vault(monkeypatch, stt_module)
    usage = _install_byok_usage(monkeypatch, stt_module)
    monkeypatch.setattr(stt_module, "resolve_credential_name", lambda *args, **kwargs: "Support ElevenLabs")
    captured: dict = {}

    async def _transcribe(credentials, model, file, language):
        captured["credentials"] = credentials
        return SimpleNamespace(text="hello")

    monkeypatch.setattr(stt_module.elevenlabs_sdk, "transcribe", _transcribe)
    monkeypatch.setattr(
        ElevenLabsSTTProvider, "get_audio_duration", lambda self, _: 2.0
    )
    user = _user()
    request = _stt_request(credential_name="support-el")

    response = asyncio.run(ElevenLabsSTTProvider().transcribe(request, user))

    assert response.status == "completed"
    assert captured["credentials"] == {
        "api_key": BYOK_KEY,
        "api_base": "https://byok.example.com/v1",
    }
    assert vault.calls == [
        {
            "credential": "support-el",
            "jwt": "jwt-token",
            "env_type": "dev",
            "tenant_id": str(user.tenant_id),
            "space_id": "space-1",
            "model_call": True,
            "provider": "elevenlabs",
            "model": "scribe_v2",
            "capability": "stt",
        }
    ]
    assert usage.posts == [
        (
            "elevenlabs",
            [
                {
                    "ServiceType": "ElevenLabsScribeV2",
                    "Provider": "elevenlabs",
                    "Model": "scribe_v2",
                    "ConsumedUnit": 2.0,
                    "UnitType": "Seconds",
                    "CredentialName": "Support ElevenLabs",
                    "RefType": request.ref_type,
                    "RefId": request.ref_id,
                    "RefName": request.ref_name,
                    "Action": request.action,
                    "TriggeredByAgent": request.ref_name,
                    "SpaceId": "space-1",
                }
            ],
            "jwt-token",
        )
    ]


def test_legacy_stt_bad_key_is_reported_without_the_key_in_response_or_logs(monkeypatch):
    billing = _install_credit(monkeypatch, stt_module)
    logs = _capture_logs(monkeypatch, stt_module)
    monkeypatch.setattr(
        stt_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(401, json={"detail": {"message": f"Bad key {KEY}"}})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            monkeypatch.setattr(sdk, "async_httpx_client", lambda: client)
            return await ElevenLabsSTTProvider().transcribe(_stt_request(), _user())

    response = asyncio.run(scenario())

    assert response.status == "failed"
    assert "Bad key" in (response.error or "")
    assert KEY not in (response.error or "")
    assert all(KEY not in line for line in logs)
    assert len(requests) == 1
    assert billing.posts == []


class _FakeRealtimeConnection:
    def __init__(self, calls: dict, on_commit) -> None:
        self.calls = calls
        self.on_commit = on_commit
        self.handlers = {}

    def on(self, event, callback) -> None:
        self.handlers[event] = callback

    async def send(self, data) -> None:
        self.calls.setdefault("sent", []).append(data)

    async def commit(self) -> None:
        self.calls["commits"] = self.calls.get("commits", 0) + 1
        self.on_commit(self.handlers)

    async def close(self) -> None:
        self.calls["closes"] = self.calls.get("closes", 0) + 1


def _install_realtime(monkeypatch, calls: dict, on_commit) -> None:
    connection = _FakeRealtimeConnection(calls, on_commit)

    class _Realtime:
        async def connect(self, options):
            calls["options"] = options
            return connection

    class _SpeechToText:
        realtime = _Realtime()

    class _Client:
        speech_to_text = _SpeechToText()

    def build_client(api_key, api_base):
        calls["api_key"] = api_key
        calls["api_base"] = api_base
        return _Client()

    monkeypatch.setattr(sdk, "build_client", build_client)
    monkeypatch.setattr(stt_module, "_REALTIME_SETTLE_SECONDS", 0.3)
    monkeypatch.setattr(stt_module, "_REALTIME_REPLY_TIMEOUT_SECONDS", 1.0)


def test_legacy_stt_stream_uses_sdk_realtime_and_records_platform_credit(monkeypatch):
    billing = _install_credit(monkeypatch, stt_module)
    logs = _capture_logs(monkeypatch, stt_module)
    monkeypatch.setattr(
        stt_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    monkeypatch.setattr(stt_module, "_REALTIME_CHUNK_DELAY_SECONDS", 0)
    monkeypatch.setattr(ElevenLabsSTTProvider, "get_audio_duration", lambda self, _: 1.0)
    calls: dict = {}

    def on_commit(handlers):
        handlers[RealtimeEvents.PARTIAL_TRANSCRIPT]({"text": "hel"})
        handlers[RealtimeEvents.COMMITTED_TRANSCRIPT]({"text": "hello"})

    _install_realtime(monkeypatch, calls, on_commit)
    job_id = "job-1"
    user = _user()
    request = _stt_request()

    async def scenario():
        stt_providers_manager.active_stt_jobs[job_id] = None
        try:
            return [
                line
                async for line in ElevenLabsSTTProvider().stream_transcription(
                    request, job_id, user
                )
            ]
        finally:
            stt_providers_manager.active_stt_jobs.pop(job_id, None)

    lines = asyncio.run(scenario())
    chunks = [json.loads(line) for line in lines]

    assert [chunk["output"] for chunk in chunks[:-1]] == ["hel", "hello"]
    assert [chunk["is_final"] for chunk in chunks[:-1]] == [False, True]
    assert chunks[-1]["status"] == "completed"
    assert chunks[-1]["output"] == "hello "
    assert chunks[-1]["token_count"] == 1.0
    assert calls["api_key"] == KEY
    assert calls["api_base"] == BASE
    assert calls["options"] == {
        "model_id": "scribe_v2",
        "audio_format": AudioFormat.PCM_16000,
        "sample_rate": 16000,
        "commit_strategy": CommitStrategy.MANUAL,
        "language_code": "en",
    }
    assert calls["sent"] == [{"audio_base_64": base64.b64encode(b"audio-bytes").decode()}]
    assert calls["commits"] == 1
    assert calls["closes"] == 1
    assert all(KEY not in line for line in logs)
    assert billing.checks == [("elevenlabs", "jwt-token")]
    assert billing.posts[0][0] == "elevenlabs"
    assert billing.posts[0][1][0]["ServiceType"] == "ElevenLabsScribeV2"
    assert billing.posts[0][1][0]["SpaceId"] == "space-1"


def test_legacy_stt_stream_bounds_buffered_events_and_keeps_the_committed_result(monkeypatch):
    billing = _install_credit(monkeypatch, stt_module)
    monkeypatch.setattr(
        stt_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    monkeypatch.setattr(stt_module, "_REALTIME_CHUNK_DELAY_SECONDS", 0)
    monkeypatch.setattr(ElevenLabsSTTProvider, "get_audio_duration", lambda self, _: 1.0)
    calls: dict = {}

    def on_commit(handlers):
        for index in range(stt_module._REALTIME_EVENT_QUEUE_SIZE * 4):
            handlers[RealtimeEvents.PARTIAL_TRANSCRIPT]({"text": f"partial-{index}"})
        handlers[RealtimeEvents.COMMITTED_TRANSCRIPT]({"text": "hello"})

    _install_realtime(monkeypatch, calls, on_commit)
    job_id = "job-flood"

    async def scenario():
        stt_providers_manager.active_stt_jobs[job_id] = None
        try:
            return [
                line
                async for line in ElevenLabsSTTProvider().stream_transcription(
                    _stt_request(), job_id, _user()
                )
            ]
        finally:
            stt_providers_manager.active_stt_jobs.pop(job_id, None)

    chunks = [json.loads(line) for line in asyncio.run(scenario())]

    assert len(chunks) <= stt_module._REALTIME_EVENT_QUEUE_SIZE + 2
    assert chunks[-1]["status"] == "completed"
    assert chunks[-1]["output"] == "hello "
    assert billing.posts


def test_legacy_stt_stream_keeps_a_committed_transcript_before_close(monkeypatch):
    billing = _install_credit(monkeypatch, stt_module)
    monkeypatch.setattr(
        stt_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    monkeypatch.setattr(stt_module, "_REALTIME_CHUNK_DELAY_SECONDS", 0)
    monkeypatch.setattr(ElevenLabsSTTProvider, "get_audio_duration", lambda self, _: 1.0)
    calls: dict = {}

    def on_commit(handlers):
        for index in range(stt_module._REALTIME_EVENT_QUEUE_SIZE - 1):
            handlers[RealtimeEvents.PARTIAL_TRANSCRIPT]({"text": f"partial-{index}"})
        handlers[RealtimeEvents.COMMITTED_TRANSCRIPT]({"text": "hello"})
        handlers[RealtimeEvents.CLOSE]({})

    _install_realtime(monkeypatch, calls, on_commit)
    job_id = "job-close"

    async def scenario():
        stt_providers_manager.active_stt_jobs[job_id] = None
        try:
            return [
                line
                async for line in ElevenLabsSTTProvider().stream_transcription(
                    _stt_request(), job_id, _user()
                )
            ]
        finally:
            stt_providers_manager.active_stt_jobs.pop(job_id, None)

    chunks = [json.loads(line) for line in asyncio.run(scenario())]

    assert any(
        chunk.get("output") == "hello" and chunk.get("is_final") is True
        for chunk in chunks
    )
    assert chunks[-1]["status"] == "completed"
    assert chunks[-1]["output"] == "hello "
    assert billing.posts


def _stream_transcript(monkeypatch, on_commit) -> list[dict]:
    _install_credit(monkeypatch, stt_module)
    monkeypatch.setattr(
        stt_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    monkeypatch.setattr(stt_module, "_REALTIME_CHUNK_DELAY_SECONDS", 0)
    monkeypatch.setattr(ElevenLabsSTTProvider, "get_audio_duration", lambda self, _: 1.0)
    _install_realtime(monkeypatch, {}, on_commit)
    job_id = "job-commits"

    async def scenario():
        stt_providers_manager.active_stt_jobs[job_id] = None
        try:
            return [
                line
                async for line in ElevenLabsSTTProvider().stream_transcription(
                    _stt_request(), job_id, _user()
                )
            ]
        finally:
            stt_providers_manager.active_stt_jobs.pop(job_id, None)

    return [json.loads(line) for line in asyncio.run(scenario())]


def test_legacy_stt_stream_keeps_every_commit_including_a_late_one(monkeypatch):
    def on_commit(handlers):
        handlers[RealtimeEvents.COMMITTED_TRANSCRIPT]({"text": "first"})
        asyncio.get_running_loop().call_later(
            0.1, handlers[RealtimeEvents.COMMITTED_TRANSCRIPT], {"text": "second"}
        )

    chunks = _stream_transcript(monkeypatch, on_commit)

    assert chunks[-1]["status"] == "completed"
    assert chunks[-1]["output"] == "first second "


def test_legacy_stt_stream_accepts_a_refused_final_commit_after_an_automatic_one(monkeypatch):
    def on_commit(handlers):
        handlers[RealtimeEvents.ERROR]({"message_type": "commit_throttled", "error": "Commit ignored"})
        handlers[RealtimeEvents.COMMITTED_TRANSCRIPT]({"text": "all of it"})

    chunks = _stream_transcript(monkeypatch, on_commit)

    assert chunks[-1]["status"] == "completed"
    assert chunks[-1]["output"] == "all of it "


def test_legacy_stt_stream_reports_a_refused_commit_when_nothing_was_transcribed(monkeypatch):
    def on_commit(handlers):
        handlers[RealtimeEvents.ERROR]({"message_type": "commit_throttled", "error": "Commit ignored"})

    chunks = _stream_transcript(monkeypatch, on_commit)

    assert chunks == [{"error": "Commit ignored", "request_id": "job-commits"}]


@pytest.mark.parametrize("voice", ["../user", "..", "abc?enable_logging=false", "a/b", "a#b", ""])
def test_sdk_rejects_a_voice_id_that_would_change_the_url(voice):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=b"audio")

    async def scenario():
        credentials = {"api_key": KEY, "api_base": BASE}
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(sdk.ElevenLabsCallError) as plain:
                await sdk.synthesize(credentials, "m", "hi", voice, 1.0, http_client=client)
            with pytest.raises(sdk.ElevenLabsCallError) as streamed:
                async for _ in sdk.stream_speech(credentials, "m", "hi", voice, 1.0, http_client=client):
                    pass
        return plain.value, streamed.value

    for error in asyncio.run(scenario()):
        assert error.status_code == 400
        assert error.message == "Invalid ElevenLabs voice ID."
    assert requests == []


def test_sdk_translates_short_voice_names_and_leaves_ids_alone():
    assert sdk.voice_id_for_alias(" Alloy ") == "21m00Tcm4TlvDq8ikWAM"
    assert sdk.voice_id_for_alias("JBFqnCBsd6RMkjVDRZzb") == "JBFqnCBsd6RMkjVDRZzb"


def test_legacy_stt_stream_error_yields_safe_json_without_the_key(monkeypatch):
    billing = _install_credit(monkeypatch, stt_module)
    logs = _capture_logs(monkeypatch, stt_module)
    monkeypatch.setattr(
        stt_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    monkeypatch.setattr(stt_module, "_REALTIME_CHUNK_DELAY_SECONDS", 0)
    calls: dict = {}

    def on_commit(handlers):
        handlers[RealtimeEvents.ERROR](
            {"detail": {"message": f"The key {KEY} was rejected"}}
        )

    _install_realtime(monkeypatch, calls, on_commit)
    job_id = "job-error"

    async def scenario():
        stt_providers_manager.active_stt_jobs[job_id] = None
        try:
            return [
                line
                async for line in ElevenLabsSTTProvider().stream_transcription(
                    _stt_request(), job_id, _user()
                )
            ]
        finally:
            stt_providers_manager.active_stt_jobs.pop(job_id, None)

    lines = asyncio.run(scenario())

    assert len(lines) == 1
    body = json.loads(lines[0])
    assert body["request_id"] == job_id
    assert "rejected" in body["error"]
    assert KEY not in body["error"]
    assert all(KEY not in line for line in logs)
    assert calls["closes"] == 1
    assert billing.posts == []


# ---------------------------------------------------------------------------
# Legacy TTS provider
# ---------------------------------------------------------------------------


def test_legacy_tts_uses_the_sdk_and_records_platform_credit(monkeypatch):
    billing = _install_credit(monkeypatch, tts_module)
    monkeypatch.setattr(
        tts_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    captured: dict = {}

    async def _synthesize(credentials, model, text, voice, speed):
        captured.update(
            {
                "credentials": credentials,
                "model": model,
                "text": text,
                "voice": voice,
                "speed": speed,
            }
        )
        return b"mp3-bytes"

    monkeypatch.setattr(tts_module.elevenlabs_sdk, "synthesize", _synthesize)
    user = _user()
    request = _tts_request()

    response = asyncio.run(ElevenLabsTTSProvider().synthesize(request, user))

    assert response.status == "completed"
    assert response.output == base64.b64encode(b"mp3-bytes").decode()
    assert response.token_count == len("Hello there")
    assert captured == {
        "credentials": {"api_key": KEY, "api_base": BASE},
        "model": "eleven_multilingual_v2",
        "text": "Hello there",
        "voice": "voice-1",
        "speed": 1.25,
    }
    assert billing.checks == [("elevenlabs_tts", "jwt-token")]
    assert billing.posts == [
        (
            "elevenlabs_tts",
            [
                {
                    "ServiceType": "ElevenLabsMultilingualV2",
                    "ConsumedUnit": len("Hello there"),
                    "RefType": request.ref_type,
                    "RefId": request.ref_id,
                    "RefName": request.ref_name,
                    "Action": request.action,
                    "TriggeredByAgent": request.ref_name,
                }
            ],
            "jwt-token",
        )
    ]


def test_legacy_tts_byok_uses_the_vault_key_and_records_byok_usage(monkeypatch):
    vault = _install_vault(monkeypatch, tts_module)
    usage = _install_byok_usage(monkeypatch, tts_module)
    monkeypatch.setattr(tts_module, "resolve_credential_name", lambda *args, **kwargs: "Support Voice")
    captured: dict = {}

    async def _synthesize(credentials, model, text, voice, speed):
        captured["credentials"] = credentials
        return b"audio"

    monkeypatch.setattr(tts_module.elevenlabs_sdk, "synthesize", _synthesize)
    user = _user()
    request = _tts_request(credential_name="support-voice")

    response = asyncio.run(ElevenLabsTTSProvider().synthesize(request, user))

    assert response.status == "completed"
    assert captured["credentials"] == {
        "api_key": BYOK_KEY,
        "api_base": "https://byok.example.com/v1",
    }
    assert vault.calls == [
        {
            "credential": "support-voice",
            "jwt": "jwt-token",
            "env_type": "dev",
            "tenant_id": str(user.tenant_id),
            "space_id": "space-1",
            "model_call": True,
            "provider": "elevenlabs",
            "model": "eleven_multilingual_v2",
            "capability": "tts",
        }
    ]
    assert usage.posts == [
        (
            "elevenlabs_tts",
            [
                {
                    "ServiceType": "ElevenLabsMultilingualV2",
                    "Provider": "elevenlabs",
                    "Model": "eleven_multilingual_v2",
                    "ConsumedUnit": len("Hello there"),
                    "UnitType": "Characters",
                    "CredentialName": "Support Voice",
                    "RefType": request.ref_type,
                    "RefId": request.ref_id,
                    "RefName": request.ref_name,
                    "Action": request.action,
                    "TriggeredByAgent": request.ref_name,
                    "SpaceId": "space-1",
                }
            ],
            "jwt-token",
        )
    ]


def test_legacy_tts_bad_key_is_reported_without_the_key_in_response_or_logs(monkeypatch):
    billing = _install_credit(monkeypatch, tts_module)
    logs = _capture_logs(monkeypatch, tts_module)
    monkeypatch.setattr(
        tts_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(401, json={"detail": {"message": f"Bad key {KEY}"}})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            monkeypatch.setattr(sdk, "async_httpx_client", lambda: client)
            return await ElevenLabsTTSProvider().synthesize(_tts_request(), _user())

    response = asyncio.run(scenario())

    assert response.status == "failed"
    assert "Bad key" in (response.error or "")
    assert KEY not in (response.error or "")
    assert all(KEY not in line for line in logs)
    assert len(requests) == 1
    assert billing.posts == []


def test_legacy_tts_streams_sdk_chunks_and_records_platform_credit(monkeypatch):
    billing = _install_credit(monkeypatch, tts_module)
    monkeypatch.setattr(
        tts_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    captured: dict = {}

    async def body():
        yield b"\x00\x01"
        yield b"\x02\x03"

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key"] = request.headers["xi-api-key"]
        captured["content"] = request.content
        return httpx.Response(200, content=body())

    job_id = "tts-job"
    user = _user()
    request = _tts_request()

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            monkeypatch.setattr(sdk, "async_httpx_client", lambda: client)
            tts_providers_manager.active_tts_jobs[job_id] = None
            try:
                return [
                    line
                    async for line in ElevenLabsTTSProvider().stream_synthesis(
                        request, job_id, user
                    )
                ]
            finally:
                tts_providers_manager.active_tts_jobs.pop(job_id, None)

    lines = asyncio.run(scenario())
    chunks = [json.loads(line) for line in lines]

    assert [
        base64.b64decode(chunk["output"]) for chunk in chunks[:-1]
    ] == [b"\x00\x01", b"\x02\x03"]
    assert [chunk["is_final"] for chunk in chunks[:-1]] == [False, False]
    assert base64.b64decode(chunks[-1]["output"]) == b"\x00\x01\x02\x03"
    assert chunks[-1]["status"] == "completed"
    assert chunks[-1]["token_count"] == len("Hello there")
    assert captured["url"] == "https://api.elevenlabs.io/v1/text-to-speech/voice-1/stream"
    assert captured["key"] == KEY
    assert json.loads(captured["content"]) == {
        "text": "Hello there",
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"speed": 1.25},
    }
    assert billing.checks == [("elevenlabs_tts", "jwt-token")]
    assert billing.posts == [
        (
            "elevenlabs_tts",
            [
                {
                    "ServiceType": "ElevenLabsMultilingualV2",
                    "ConsumedUnit": len("Hello there"),
                    "RefType": request.ref_type,
                    "RefId": request.ref_id,
                    "RefName": request.ref_name,
                    "Action": request.action,
                    "TriggeredByAgent": request.ref_name,
                }
            ],
            "jwt-token",
        )
    ]


def test_legacy_tts_stream_error_yields_safe_encoded_text_without_the_key(monkeypatch):
    billing = _install_credit(monkeypatch, tts_module)
    logs = _capture_logs(monkeypatch, tts_module)
    monkeypatch.setattr(
        tts_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(401, json={"detail": {"message": f"Bad key {KEY}"}})

    job_id = "tts-error"

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            monkeypatch.setattr(sdk, "async_httpx_client", lambda: client)
            tts_providers_manager.active_tts_jobs[job_id] = None
            try:
                return [
                    line
                    async for line in ElevenLabsTTSProvider().stream_synthesis(
                        _tts_request(), job_id, _user()
                    )
                ]
            finally:
                tts_providers_manager.active_tts_jobs.pop(job_id, None)

    lines = asyncio.run(scenario())

    assert len(lines) == 1
    message = base64.b64decode(lines[0].strip()).decode()
    assert "Bad key" in message
    assert KEY not in message
    assert all(KEY not in line for line in logs)
    assert len(requests) == 1
    assert billing.posts == []


def test_legacy_tts_stream_stops_when_the_job_is_cancelled(monkeypatch):
    billing = _install_credit(monkeypatch, tts_module)
    monkeypatch.setattr(
        tts_module,
        "settings",
        SimpleNamespace(ELEVENLABS_API_KEY=KEY, ELEVENLABS_API_URL=BASE),
    )

    async def body():
        yield b"\x00\x01"
        yield b"\x02\x03"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body())

    job_id = "tts-cancel"

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            monkeypatch.setattr(sdk, "async_httpx_client", lambda: client)
            tts_providers_manager.active_tts_jobs[job_id] = None
            provider = ElevenLabsTTSProvider()
            stream = provider.stream_synthesis(_tts_request(), job_id, _user())
            try:
                first = await anext(stream)
                tts_providers_manager.active_tts_jobs.pop(job_id, None)
                rest = [line async for line in stream]
                return [first, *rest]
            finally:
                tts_providers_manager.active_tts_jobs.pop(job_id, None)

    lines = asyncio.run(scenario())
    chunks = [json.loads(line) for line in lines]

    assert len(chunks) == 2
    assert base64.b64decode(chunks[0]["output"]) == b"\x00\x01"
    assert chunks[0]["is_final"] is False
    assert base64.b64decode(chunks[1]["output"]) == b"\x00\x01"
    assert chunks[1]["status"] == "completed"
    assert billing.posts


# ---------------------------------------------------------------------------
# Provider folder ownership
# ---------------------------------------------------------------------------


def test_old_elevenlabs_provider_modules_and_imports_are_gone():
    assert importlib.util.find_spec("app.features.stt_providers.stt_providers_elevenlabs") is None
    assert importlib.util.find_spec("app.features.tts_providers.tts_providers_elevenlabs") is None
    assert isinstance(get_stt_provider("ElevenLabs"), ElevenLabsSTTProvider)
    assert isinstance(get_tts_provider("ElevenLabs"), ElevenLabsTTSProvider)
