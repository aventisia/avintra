"""Voice catalog tests for the LiteLLM TTS and realtime paths.

No external provider is called: ElevenLabs and Gemini HTTP are stubbed, OpenAI
and Azure use static tables, and credential resolution is stubbed per test.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_litellm_voice_catalog.py -q
"""
from __future__ import annotations

import asyncio
import json
import socket
import uuid

import httpx
import jwt
import pytest
from fastapi import FastAPI, HTTPException
from starlette.testclient import TestClient

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_executor import ResponseTooLargeError
from app.features.custom_tools.url_guard import UnsafeUrlError
from app.features.litellm.core.credentials import CredentialResolution
from app.features.litellm.tts.litellm_tts_provider import canonical_voice
from app.features.litellm.voice_catalog import (
    catalog,
    elevenlabs,
    gemini,
    provider_http,
    routes,
    service,
)
from app.features.litellm.voice_catalog.provider_http import ProviderCredential
from app.features.litellm.voice_catalog.schemas import LanguageInfo, VoiceInfo
from app.features.litellm.voice_catalog.service import voice_catalog_service

VOICES_PATH = "/v2/llm/voices"
LANGUAGES_PATH = "/v2/llm/languages"


def _user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="voice-catalog-tester",
        email="voice-catalog-tester@example.com",
        roles=["User"],
        tenant_id=uuid.uuid4(),
    )


def _access_token() -> str:
    audience = f"https://{settings.APP_BASE_URL}"
    payload = {
        "uid": str(uuid.uuid4()),
        "uname": "voice-catalog-tester",
        "email": "voice-catalog-tester@example.com",
        "tntid": str(uuid.uuid4()),
        "http://schemas.microsoft.com/ws/2008/06/identity/claims/role": ["User"],
        "aud": audience,
        "iss": audience,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS512")


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    client.cookies.set("AccessToken", _access_token())
    return client


def _stub_elevenlabs(monkeypatch, fetch) -> None:
    async def _adapter(path, credential):
        return await fetch(path, credential.api_base, credential.api_key)

    monkeypatch.setattr(elevenlabs, "_fetch_elevenlabs", _adapter)


def _fetch_elevenlabs(path, api_base, api_key):
    return elevenlabs._fetch_elevenlabs(path, ProviderCredential(api_base, api_key))


def _gemini_voice(voice_id, language_code="en-US", kind="prebuilt", **extra):
    return {
        "id": voice_id,
        "display_name": voice_id.title(),
        "language_code": language_code,
        "type": kind,
        **extra,
    }


_GEMINI_VOICES = [
    _gemini_voice("puck"),
    _gemini_voice("kore"),
    _gemini_voice("de-de-advisor-1", "de-DE", accent="Standard", gender="female"),
    _gemini_voice("hi-in-tutor-1", "hi-IN"),
    _gemini_voice("voice_abc123", "en-US", "replicated", display_name="My Voice"),
]


@pytest.fixture
def gemini_calls(monkeypatch):
    paths: list[str] = []

    async def _fetch(path, credential):
        paths.append(path)
        if "page_token=next" in path:
            return {"voices": _GEMINI_VOICES[2:]}
        return {"voices": _GEMINI_VOICES[:2], "next_page_token": "next"}

    monkeypatch.setattr(gemini, "_fetch_gemini", _fetch)
    return paths


@pytest.fixture(autouse=True)
def credential_calls(monkeypatch):
    calls: list[dict] = []
    api_bases = {
        "elevenlabs": "https://elevenlabs.test/v1",
        "gemini": "https://gemini.test/v1beta",
        "openai": "https://openai.test/v1",
        "azure": "https://azure.test/v1",
    }

    def _resolve(provider, credential_name, user, **kwargs):
        calls.append(
            {
                "provider": provider,
                "credential_name": credential_name,
                "user": user,
                **kwargs,
            }
        )
        return CredentialResolution(
            kwargs={
                "api_key": f"{provider}-key",
                "api_base": api_bases.get(provider, "https://provider.test/v1"),
            },
            uses_platform_credentials=credential_name is None,
            credential_name=credential_name,
        )

    monkeypatch.setattr(service, "resolve_credentials", _resolve)
    return calls


def _models_payload(*languages: str, model: str = "eleven_multilingual_v2"):
    return [
        {
            "model_id": model,
            "languages": [{"language_id": code, "name": code.upper()} for code in languages],
        }
    ]


def test_openai_tts_voices_and_languages_use_the_static_catalog(credential_calls):
    languages_response = _client().get(
        LANGUAGES_PATH,
        params={"provider": "openai", "model": "gpt-4o-mini-tts", "capability": "tts"},
    )

    assert languages_response.status_code == 200
    languages = languages_response.json()
    assert languages["provider"] == "openai"
    assert languages["model"] == "gpt-4o-mini-tts"
    assert languages["capability"] == "tts"
    assert languages["count"] == len(languages["languages"]) == 57
    assert {"id": "en", "name": "English"} in languages["languages"]
    assert {"id": "hi", "name": "Hindi"} in languages["languages"]

    voices_response = _client().get(
        VOICES_PATH,
        params={
            "provider": "openai",
            "model": "gpt-4o-mini-tts",
            "capability": "tts",
            "language": "en",
        },
    )

    assert voices_response.status_code == 200
    body = voices_response.json()
    assert body["provider"] == "openai"
    assert body["model"] == "gpt-4o-mini-tts"
    assert body["capability"] == "tts"
    assert body["count"] == len(body["voices"]) == 13
    assert body["voices"][0] == {"id": "alloy", "name": "Alloy", "sample": None}
    assert [call["provider"] for call in credential_calls] == ["openai", "openai"]


def test_openai_voices_require_an_offered_language():
    missing = _client().get(VOICES_PATH, params={"provider": "openai", "model": "tts-1"})

    assert missing.status_code == 400
    assert missing.json()["detail"] == "Language is required."

    rejected = _client().get(
        VOICES_PATH, params={"provider": "openai", "model": "tts-1", "language": "xx"}
    )

    assert rejected.status_code == 400
    assert "Language 'xx' is not supported" in rejected.json()["detail"]


def test_openai_tts_1_models_offer_only_their_smaller_voice_set():
    for model, expected in (("tts-1", 9), ("tts-1-hd", 9), ("gpt-4o-mini-tts-2025-12-15", 13)):
        voices = _client().get(
            VOICES_PATH,
            params={"provider": "openai", "model": model, "language": "en"},
        ).json()["voices"]

        voice_ids = {voice["id"] for voice in voices}
        assert len(voice_ids) == expected
        assert {"alloy", "shimmer"} <= voice_ids
        assert bool({"ballad", "verse", "marin", "cedar"} & voice_ids) == (expected == 13)


def test_openai_realtime_uses_the_smaller_voice_set_with_english_only():
    languages = _client().get(
        LANGUAGES_PATH,
        params={"provider": "openai", "model": "gpt-realtime", "capability": "realtime"},
    ).json()
    assert languages["capability"] == "realtime"
    assert languages["languages"] == [{"id": "en", "name": "English"}]
    assert languages["count"] == 1

    voices = _client().get(
        VOICES_PATH,
        params={
            "provider": "openai",
            "model": "gpt-realtime",
            "capability": "realtime",
            "language": "en",
        },
    ).json()
    voice_ids = {voice["id"] for voice in voices["voices"]}
    assert voices["capability"] == "realtime"
    assert voice_ids == {
        "alloy",
        "ash",
        "ballad",
        "coral",
        "echo",
        "sage",
        "shimmer",
        "verse",
        "marin",
        "cedar",
    }
    assert not {"fable", "onyx", "nova"} & voice_ids

    rejected = _client().get(
        VOICES_PATH,
        params={
            "provider": "openai",
            "model": "gpt-realtime",
            "capability": "realtime",
            "language": "fr",
        },
    )
    assert rejected.status_code == 400
    assert "Language 'fr' is not supported" in rejected.json()["detail"]


def test_openai_capability_mismatches_are_rejected_but_unknown_models_use_static_catalog():
    capability_mismatch = _client().get(
        VOICES_PATH,
        params={
            "provider": "openai",
            "model": "gpt-4o",
            "capability": "tts",
            "language": "en",
        },
    )
    assert capability_mismatch.status_code == 400
    assert "not a tts model" in capability_mismatch.json()["detail"]

    unknown = _client().get(
        VOICES_PATH,
        params={
            "provider": "openai",
            "model": "gpt-not-a-voice-model",
            "capability": "tts",
            "language": "en",
        },
    )
    assert unknown.status_code == 200
    assert unknown.json()["count"] == 13

    wrong_mode = _client().get(
        VOICES_PATH,
        params={
            "provider": "openai",
            "model": "gpt-realtime",
            "capability": "tts",
            "language": "en",
        },
    )
    assert wrong_mode.status_code == 400


def test_azure_uses_the_static_openai_table(credential_calls):
    response = _client().get(
        VOICES_PATH,
        params={"provider": "azure", "model": "tts-1", "capability": "tts", "language": "en"},
    )

    assert response.status_code == 200
    assert "alloy" in {voice["id"] for voice in response.json()["voices"]}

    realtime = _client().get(
        LANGUAGES_PATH,
        params={"provider": "azure", "model": "gpt-realtime", "capability": "realtime"},
    )
    assert realtime.status_code == 200
    assert realtime.json()["capability"] == "realtime"
    assert realtime.json()["languages"] == [{"id": "en", "name": "English"}]
    assert [call["provider"] for call in credential_calls] == ["azure", "azure"]


@pytest.mark.parametrize("provider", ["openai", "azure", "gemini", "elevenlabs"])
def test_every_provider_requires_a_credential(monkeypatch, provider):
    monkeypatch.delenv("AZURE_API_KEY", raising=False)
    monkeypatch.setattr(
        service, "resolve_credentials", lambda *args, **kwargs: CredentialResolution()
    )
    model = {
        "openai": "tts-1",
        "azure": "tts-1",
        "gemini": "gemini-2.5-flash-preview-tts",
        "elevenlabs": "eleven_multilingual_v2",
    }[provider]

    response = _client().get(LANGUAGES_PATH, params={"provider": provider, "model": model})

    assert response.status_code == 400
    assert response.json()["detail"] == "No valid credentials found."


def test_azure_platform_key_may_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("AZURE_API_KEY", "environment-key")
    monkeypatch.setattr(
        service, "resolve_credentials", lambda *args, **kwargs: CredentialResolution()
    )

    response = _client().get(LANGUAGES_PATH, params={"provider": "azure", "model": "tts-1"})

    assert response.status_code == 200


def test_gemini_languages_are_the_base_languages_of_the_live_voices(gemini_calls):
    response = _client().get(
        LANGUAGES_PATH,
        params={"provider": "googlegemini", "model": "gemini-2.5-flash-preview-tts"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "gemini"
    assert body["languages"] == [
        {"id": "en", "name": "English"},
        {"id": "de", "name": "German"},
        {"id": "hi", "name": "Hindi"},
    ]
    assert gemini_calls == [
        "/v1beta/voices?page_size=1000",
        "/v1beta/voices?page_size=1000&page_token=next",
    ]


@pytest.mark.parametrize(
    ("model", "capability", "language", "expected"),
    [
        ("gemini-2.5-flash-preview-tts", "tts", "de", ["puck", "kore"]),
        ("gemini-3.1-flash-tts-preview", "tts", "de", ["puck", "kore"]),
        ("gemini/gemini-3.8-flash-tts", "tts", "de", ["voice_abc123", "puck", "kore", "de-de-advisor-1"]),
        ("gemini-3.8-flash-lite-tts", "tts", "hi", ["voice_abc123", "puck", "kore", "hi-in-tutor-1"]),
        ("gemini-3.8-live", "realtime", "de", ["puck", "kore"]),
    ],
)
def test_gemini_voices_depend_on_the_model_and_language(
    gemini_calls, model, capability, language, expected
):
    response = _client().get(
        VOICES_PATH,
        params={
            "provider": "gemini",
            "model": model,
            "capability": capability,
            "language": language,
        },
    )

    assert response.status_code == 200
    assert [voice["id"] for voice in response.json()["voices"]] == expected


def test_gemini_names_custom_and_library_voices(gemini_calls):
    voices = _client().get(
        VOICES_PATH,
        params={"provider": "gemini", "model": "gemini-3.8-flash-tts", "language": "de"},
    ).json()["voices"]

    assert [voice["name"] for voice in voices] == [
        "My Voice (Custom)",
        "Puck",
        "Kore",
        "De-De-Advisor-1 (Standard, female)",
    ]


def test_gemini_rejects_an_unoffered_language(gemini_calls):
    response = _client().get(
        VOICES_PATH,
        params={"provider": "gemini", "model": "gemini-3.8-flash-tts", "language": "xx"},
    )

    assert response.status_code == 400
    assert "Language 'xx' is not supported" in response.json()["detail"]


def test_gemini_chat_model_is_accepted_for_realtime(gemini_calls):
    response = _client().get(
        LANGUAGES_PATH,
        params={"provider": "googlegemini", "model": "gemini-2.5-flash", "capability": "realtime"},
    )

    assert response.status_code == 200
    assert response.json()["capability"] == "realtime"


def test_gemini_bad_key_is_reported_as_a_rejected_credential(monkeypatch):
    async def _fetch(path, credential):
        request = httpx.Request("GET", "https://gemini.test/v1beta/voices")
        raise httpx.HTTPStatusError(
            "bad key",
            request=request,
            response=httpx.Response(
                400, request=request, content=b'{"reason": "API_KEY_INVALID"}'
            ),
        )

    monkeypatch.setattr(gemini, "_fetch_gemini", _fetch)

    response = _client().get(
        LANGUAGES_PATH, params={"provider": "gemini", "model": "gemini-3.8-flash-tts"}
    )

    assert response.status_code == 400
    assert "credential was rejected" in response.json()["detail"]


def test_elevenlabs_voices_match_label_or_verified_language(monkeypatch):
    voices = [
        {"voice_id": "label", "name": "Label", "labels": {"language": "de"}},
        {
            "voice_id": "verified",
            "name": "Verified",
            "labels": {"language": "en"},
            "verified_languages": [{"language": "de-DE"}],
        },
        {"voice_id": "untagged", "name": "Untagged", "labels": {}},
        {"voice_id": "english", "name": "English", "labels": {"language": "en"}},
    ]

    async def _fetch(path, api_base, api_key):
        if path == "/v1/models":
            return _models_payload("en", "de")
        return {"voices": voices, "has_more": False}

    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        VOICES_PATH,
        params={"provider": "elevenlabs", "model": "eleven_multilingual_v2", "language": "de"},
    )

    assert [voice["id"] for voice in response.json()["voices"]] == [
        "label",
        "verified",
        "untagged",
    ]


@pytest.mark.parametrize("platform_address", [True, False])
def test_only_user_supplied_addresses_must_be_public(monkeypatch, platform_address):
    async def _send(client, **kwargs):
        return 200, b"[]"

    monkeypatch.setattr(provider_http, "send_capped_request", _send)
    credential = ProviderCredential("http://127.0.0.1:5999/v1", "api-key", platform_address)
    fetch = elevenlabs._fetch_elevenlabs("/v1/models", credential)

    if platform_address:
        assert asyncio.run(fetch) == []
    else:
        with pytest.raises(HTTPException) as raised:
            asyncio.run(fetch)
        assert "public" in raised.value.detail


@pytest.mark.parametrize(
    ("credential_name", "api_base", "expected"),
    [
        (None, "http://proxy.internal/v1", True),
        ("own-key", "http://proxy.internal/v1", False),
        ("own-key", None, True),
    ],
)
def test_address_is_trusted_unless_the_users_credential_supplies_it(
    credential_name, api_base, expected
):
    resolution = CredentialResolution(
        kwargs={"api_key": "key"} | ({"api_base": api_base} if api_base else {}),
        uses_platform_credentials=credential_name is None,
    )

    assert service._live_credential("elevenlabs", resolution).platform_address is expected


def test_elevenlabs_languages_come_from_the_selected_model(monkeypatch, credential_calls):
    captured: dict = {}

    async def _fetch(path, api_base, api_key):
        captured.update({"path": path, "api_base": api_base, "api_key": api_key})
        return [
            {
                "model_id": "eleven_other",
                "languages": [{"language_id": "de", "name": "German"}],
            },
            {
                "model_id": "eleven_multilingual_v2",
                "languages": [
                    {"language_id": "en", "name": "English"},
                    {"language_id": "hi", "name": "Hindi"},
                ],
            },
        ]

    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        LANGUAGES_PATH,
        params={"provider": "elevenlabs", "model": "eleven_multilingual_v2"},
    )

    assert response.status_code == 200
    assert response.json()["languages"] == [
        {"id": "en", "name": "English"},
        {"id": "hi", "name": "Hindi"},
    ]
    assert captured == {
        "path": "/v1/models",
        "api_base": "https://elevenlabs.test/v1",
        "api_key": "elevenlabs-key",
    }
    assert credential_calls[-1]["provider"] == "elevenlabs"
    assert credential_calls[-1]["model"] == "eleven_multilingual_v2"
    assert credential_calls[-1]["capability"] == "tts"


def test_elevenlabs_language_failure_has_no_static_fallback_and_logs_no_text(monkeypatch):
    secret = "sk_" + "b" * 32
    warnings: list[str] = []
    monkeypatch.setattr(
        service.logger,
        "warning",
        lambda message, *args, **kwargs: warnings.append(message % args),
    )

    async def _fetch(path, api_base, api_key):
        raise RuntimeError(f"Illegal header value b'{secret}  '")

    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        LANGUAGES_PATH,
        params={"provider": "elevenlabs", "model": "eleven_v3"},
    )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "The ElevenLabs voice catalog is unavailable. Try again later."
    )
    assert warnings == [
        "[LLM-V2] ElevenLabs language catalog unavailable: RuntimeError"
    ]


def test_elevenlabs_unknown_model_is_rejected(monkeypatch):
    async def _fetch(path, api_base, api_key):
        return [
            {
                "model_id": "eleven_multilingual_v2",
                "languages": [{"language_id": "en", "name": "English"}],
            }
        ]

    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        LANGUAGES_PATH,
        params={"provider": "elevenlabs", "model": "eleven_unknown"},
    )

    assert response.status_code == 400
    assert "Unsupported voice model" in response.json()["detail"]


def test_elevenlabs_voices_require_offered_language_and_filter_by_language(monkeypatch):
    paths: list[str] = []

    async def _fetch(path, api_base, api_key):
        paths.append(path)
        if path == "/v1/models":
            return _models_payload("en", "hi")
        return {
            "voices": [
                {
                    "voice_id": "voice-1",
                    "name": "Rachel",
                    "preview_url": "https://cdn.example/rachel.mp3",
                }
            ],
            "has_more": False,
        }

    _stub_elevenlabs(monkeypatch, _fetch)

    unsupported = _client().get(
        VOICES_PATH,
        params={
            "provider": "elevenlabs",
            "model": "eleven_multilingual_v2",
            "language": "fr",
        },
    )
    assert unsupported.status_code == 400
    assert paths == ["/v1/models"]

    paths.clear()
    response = _client().get(
        VOICES_PATH,
        params={
            "provider": "elevenlabs",
            "model": "eleven_multilingual_v2",
            "language": "hi",
        },
    )

    assert response.status_code == 200
    assert response.json()["voices"] == [
        {
            "id": "voice-1",
            "name": "Rachel",
            "sample": "https://cdn.example/rachel.mp3",
        }
    ]
    assert paths == ["/v1/models", "/v2/voices?page_size=100"]


def test_elevenlabs_offered_language_without_voices_returns_empty_list(monkeypatch):
    paths: list[str] = []

    async def _fetch(path, api_base, api_key):
        paths.append(path)
        if path == "/v1/models":
            return _models_payload("en", "ja")
        return {"voices": [], "has_more": False}

    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        VOICES_PATH,
        params={
            "provider": "elevenlabs",
            "model": "eleven_multilingual_v2",
            "language": "ja",
        },
    )

    assert response.status_code == 200
    assert response.json()["voices"] == []
    assert paths == ["/v1/models", "/v2/voices?page_size=100"]


def test_elevenlabs_voices_follow_pagination(monkeypatch):
    paths: list[str] = []

    async def _fetch(path, api_base, api_key):
        paths.append(path)
        if path == "/v1/models":
            return _models_payload("en")
        if "next_page_token=" not in path:
            return {
                "voices": [{"voice_id": "voice-1", "name": "Rachel"}],
                "has_more": True,
                "next_page_token": "page-2",
            }
        return {
            "voices": [{"voice_id": "voice-2", "name": "Adam"}],
            "has_more": False,
        }

    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        VOICES_PATH,
        params={"provider": "elevenlabs", "model": "eleven_multilingual_v2", "language": "en"},
    )

    assert response.status_code == 200
    assert [voice["id"] for voice in response.json()["voices"]] == ["voice-1", "voice-2"]
    assert paths == [
        "/v1/models",
        "/v2/voices?page_size=100",
        "/v2/voices?page_size=100&next_page_token=page-2",
    ]


def test_elevenlabs_later_page_failure_returns_error_not_partial_voices(monkeypatch):
    async def _fetch(path, api_base, api_key):
        if path == "/v1/models":
            return _models_payload("en")
        if "next_page_token=" not in path:
            return {
                "voices": [{"voice_id": "voice-1", "name": "Rachel"}],
                "has_more": True,
                "next_page_token": "page-2",
            }
        raise RuntimeError("provider unavailable")

    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        VOICES_PATH,
        params={"provider": "elevenlabs", "model": "eleven_multilingual_v2", "language": "en"},
    )

    assert response.status_code == 502
    assert "voices" not in response.json()


def test_elevenlabs_incomplete_or_malformed_pages_are_errors(monkeypatch):
    async def _missing_token(path, api_base, api_key):
        if path == "/v1/models":
            return _models_payload("en")
        return {"voices": [], "has_more": True}

    _stub_elevenlabs(monkeypatch, _missing_token)
    missing = _client().get(
        VOICES_PATH,
        params={"provider": "elevenlabs", "model": "eleven_multilingual_v2", "language": "en"},
    )
    assert missing.status_code == 502
    assert "incomplete page" in missing.json()["detail"]

    async def _malformed(path, api_base, api_key):
        if path == "/v1/models":
            return _models_payload("en")
        return {"voices": "not-a-list"}

    _stub_elevenlabs(monkeypatch, _malformed)
    malformed = _client().get(
        VOICES_PATH,
        params={"provider": "elevenlabs", "model": "eleven_multilingual_v2", "language": "en"},
    )
    assert malformed.status_code == 502
    assert "invalid response" in malformed.json()["detail"]


def test_elevenlabs_list_voices_resolves_credentials_once(monkeypatch, credential_calls):
    paths: list[str] = []

    async def _fetch(path, api_base, api_key):
        paths.append(path)
        if path == "/v1/models":
            return _models_payload("en")
        return {"voices": [{"voice_id": "v1", "name": "Voice"}], "has_more": False}

    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        VOICES_PATH,
        params={
            "provider": "elevenlabs",
            "model": "eleven_multilingual_v2",
            "credential_name": "  byok-credential  ",
            "language": "en",
        },
    )

    assert response.status_code == 200
    assert paths == ["/v1/models", "/v2/voices?page_size=100"]
    assert len(credential_calls) == 1
    assert credential_calls[0]["credential_name"] == "byok-credential"


def test_elevenlabs_byok_credential_is_trimmed_and_used(monkeypatch):
    captured: dict = {}

    def _resolve(provider, credential_name, user, **kwargs):
        captured.update(
            {
                "provider": provider,
                "credential_name": credential_name,
                **kwargs,
            }
        )
        return CredentialResolution(
            kwargs={"api_key": "  byok-key  ", "api_base": "https://byok.test/v1"},
            uses_platform_credentials=False,
        )

    async def _fetch(path, api_base, api_key):
        captured.update({"path": path, "api_base": api_base, "api_key": api_key})
        if path == "/v1/models":
            return _models_payload("en")
        return {"voices": [{"voice_id": "v1", "name": "Voice"}], "has_more": False}

    monkeypatch.setattr(service, "resolve_credentials", _resolve)
    _stub_elevenlabs(monkeypatch, _fetch)

    response = _client().get(
        VOICES_PATH,
        params={
            "provider": "elevenlabs",
            "model": "eleven_multilingual_v2",
            "credential_name": "  byok-credential  ",
            "language": "en",
        },
    )

    assert response.status_code == 200
    assert captured["provider"] == "elevenlabs"
    assert captured["credential_name"] == "byok-credential"
    assert captured["model"] == "eleven_multilingual_v2"
    assert captured["capability"] == "tts"
    assert captured["api_key"] == "byok-key"
    assert captured["api_base"] == "https://byok.test/v1"


def test_credentials_resolution_failures_are_distinct(monkeypatch):
    elevenlabs = {"provider": "elevenlabs", "model": "eleven_multilingual_v2"}

    def _no_key(*args, **kwargs):
        return CredentialResolution(kwargs={}, uses_platform_credentials=True)

    monkeypatch.setattr(service, "resolve_credentials", _no_key)
    missing = _client().get(LANGUAGES_PATH, params=elevenlabs)
    assert missing.status_code == 400
    assert missing.json()["detail"] == "No valid credentials found."

    def _invalid(*args, **kwargs):
        raise HTTPException(status_code=400, detail="No valid credentials found.")

    monkeypatch.setattr(service, "resolve_credentials", _invalid)
    invalid = _client().get(LANGUAGES_PATH, params=elevenlabs)
    assert invalid.status_code == 400
    assert invalid.json()["detail"] == "No valid credentials found."

    warnings: list[str] = []
    monkeypatch.setattr(
        service.logger,
        "warning",
        lambda message, *args, **kwargs: warnings.append(message % args),
    )

    def _broken(*args, **kwargs):
        raise RuntimeError("vault secret=abc123 failed")

    monkeypatch.setattr(service, "resolve_credentials", _broken)
    broken = _client().get(LANGUAGES_PATH, params=elevenlabs)
    assert broken.status_code == 502
    assert broken.json()["detail"] == (
        "The selected credential could not be loaded. Try again later."
    )
    assert warnings == ["[LLM-V2] ElevenLabs credentials unavailable: RuntimeError"]


def test_credentials_are_scoped_per_provider_model_capability_and_user(
    monkeypatch, credential_calls
):
    payload = [
        {
            "model_id": "eleven_multilingual_v2",
            "languages": [{"language_id": "en", "name": "English"}],
        },
        {
            "model_id": "eleven_v3",
            "languages": [{"language_id": "en", "name": "English"}],
        },
    ]

    async def _fetch(path, api_base, api_key):
        return payload

    _stub_elevenlabs(monkeypatch, _fetch)
    user = _user()
    asyncio.run(
        voice_catalog_service.list_languages(
            "elevenlabs", "eleven_multilingual_v2", "tts", "credential-a", user
        )
    )
    asyncio.run(
        voice_catalog_service.list_languages(
            "elevenlabs", "eleven_v3", "tts", "credential-b", user
        )
    )

    assert credential_calls[0]["provider"] == "elevenlabs"
    assert credential_calls[0]["credential_name"] == "credential-a"
    assert credential_calls[0]["model"] == "eleven_multilingual_v2"
    assert credential_calls[0]["capability"] == "tts"
    assert credential_calls[0]["user"] is user
    assert credential_calls[1]["provider"] == "elevenlabs"
    assert credential_calls[1]["credential_name"] == "credential-b"
    assert credential_calls[1]["model"] == "eleven_v3"
    assert credential_calls[1]["capability"] == "tts"
    assert credential_calls[1]["user"] is user


def test_elevenlabs_provider_errors_are_distinct(monkeypatch):
    def _http_error(status: int) -> httpx.HTTPStatusError:
        request = httpx.Request("GET", "https://elevenlabs.test/v1/models")
        return httpx.HTTPStatusError(
            "failed", request=request, response=httpx.Response(status, request=request)
        )

    def _raise(error: Exception):
        async def _fetch(path, api_base, api_key):
            raise error

        _stub_elevenlabs(monkeypatch, _fetch)
        return _client().get(
            LANGUAGES_PATH,
            params={"provider": "elevenlabs", "model": "eleven_multilingual_v2"},
        )

    rejected = _raise(_http_error(401))
    assert rejected.status_code == 400
    assert "credential was rejected" in rejected.json()["detail"]

    forbidden = _raise(_http_error(403))
    assert forbidden.status_code == 400
    assert "credential was rejected" in forbidden.json()["detail"]

    limited = _raise(_http_error(429))
    assert limited.status_code == 429
    assert "rate limit" in limited.json()["detail"]

    bad_request = _raise(_http_error(400))
    assert bad_request.status_code == 400
    assert "rejected by the provider" in bad_request.json()["detail"]

    outage = _raise(_http_error(503))
    assert outage.status_code == 502
    assert "unavailable" in outage.json()["detail"]

    assert provider_http._error_summary(_http_error(401)) == "HTTPStatusError status=401"


def test_elevenlabs_root_accepts_versioned_or_bare_bases():
    assert elevenlabs._root("https://api.elevenlabs.io") == "https://api.elevenlabs.io"
    assert elevenlabs._root("https://api.elevenlabs.io/") == "https://api.elevenlabs.io"
    assert elevenlabs._root("https://api.elevenlabs.io/v1/") == "https://api.elevenlabs.io"
    assert elevenlabs._root("https://api.elevenlabs.io/v2") == "https://api.elevenlabs.io"


def test_service_returns_provider_name_model_and_typed_responses(gemini_calls):
    languages = asyncio.run(
        voice_catalog_service.list_languages(
            "googlegemini",
            "gemini-2.5-flash-preview-tts",
            "tts",
            None,
            _user(),
        )
    )
    voices = asyncio.run(
        voice_catalog_service.list_voices(
            "openai",
            "tts-1",
            "tts",
            None,
            "en",
            _user(),
        )
    )

    assert languages.provider == "gemini"
    assert languages.model == "gemini-2.5-flash-preview-tts"
    assert languages.capability == "tts"
    assert isinstance(languages.languages[0], LanguageInfo)
    assert voices.provider == "openai"
    assert isinstance(voices.voices[0], VoiceInfo)


def test_unsupported_providers_capabilities_and_models_are_rejected():
    provider = _client().get(
        VOICES_PATH,
        params={"provider": "anthropic", "model": "claude-4.5-sonnet-20250929", "language": "en"},
    )
    assert provider.status_code == 400
    assert "Unsupported voice provider" in provider.json()["detail"]

    capability = _client().get(
        VOICES_PATH,
        params={
            "provider": "openai",
            "model": "tts-1",
            "capability": "embedding",
            "language": "en",
        },
    )
    assert capability.status_code == 400

    stt = _client().get(
        VOICES_PATH,
        params={
            "provider": "elevenlabs",
            "model": "scribe_v2",
            "capability": "tts",
            "language": "en",
        },
    )
    assert stt.status_code == 400
    assert "not a tts model" in stt.json()["detail"]


def test_static_tables_cover_openai_and_azure_only():
    assert len(catalog.static_voices("openai", "gpt-4o-mini-tts", "tts")) == 13
    assert len(catalog.static_voices("openai", "gpt-realtime", "realtime")) == 10
    assert len(catalog.static_voices("azure", "tts-1", "tts")) == 9
    assert catalog.static_voices("openai", "tts-1", "tts")[0] == VoiceInfo(
        id="alloy", name="Alloy"
    )
    assert catalog.static_voices("gemini", "gemini-3.8-flash-tts", "tts") == []
    assert catalog.static_voices("elevenlabs", "eleven_multilingual_v2", "tts") == []

    assert len(catalog.static_languages("openai", "tts")) == 57
    assert catalog.static_languages("openai", "realtime") == [
        LanguageInfo(id="en", name="English")
    ]
    assert catalog.static_languages("gemini", "tts") == []
    assert len(catalog.GEMINI_SPEECH_VOICE_IDS) == 30


class _FakeClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.parametrize(
    ("fetcher", "path", "api_base", "label"),
    [
        (
            _fetch_elevenlabs,
            "/v1/models",
            "http://127.0.0.1:5401/api",
            "ElevenLabs",
        ),
        (
            _fetch_elevenlabs,
            "/v1/models",
            "http://169.254.169.254/latest/meta-data",
            "ElevenLabs",
        ),
        (_fetch_elevenlabs, "/v1/models", "file:///etc/passwd", "ElevenLabs"),
        (
            _fetch_elevenlabs,
            "/v1/models",
            "https://user:pass@api.example.com",
            "ElevenLabs",
        ),
        (
            _fetch_elevenlabs,
            "/v1/models",
            "https://api.elevenlabs.io?x=/v1/models",
            "ElevenLabs",
        ),
        (
            _fetch_elevenlabs,
            "/v1/models",
            "https://api.elevenlabs.io/v1#frag",
            "ElevenLabs",
        ),
        (
            _fetch_elevenlabs,
            "/v1/models",
            "https://api.elevenlabs.io:bad",
            "ElevenLabs",
        ),
    ],
)
def test_live_catalog_fetches_reject_unsafe_or_malformed_credential_addresses(
    monkeypatch, fetcher, path, api_base, label
):
    def _unexpected_client():
        raise AssertionError(
            "unsafe credential addresses must be rejected before fetching"
        )

    monkeypatch.setattr(provider_http, "create_client", _unexpected_client)

    with pytest.raises(HTTPException) as raised:
        asyncio.run(fetcher(path, api_base, "api-key"))

    assert raised.value.status_code == 400
    assert label in raised.value.detail


@pytest.mark.parametrize(
    (
        "fetcher",
        "path",
        "api_base",
        "expected_url",
        "expected_params",
        "expected_request_url",
        "expected_headers",
    ),
    [
        (
            _fetch_elevenlabs,
            "/v1/models",
            "https://93.184.216.34/v1",
            "https://93.184.216.34/v1/models",
            {},
            "https://93.184.216.34/v1/models",
            {"xi-api-key": "api-key"},
        ),
        (
            _fetch_elevenlabs,
            "/v2/voices?page_size=100",
            "https://93.184.216.34/v1",
            "https://93.184.216.34/v2/voices",
            {"page_size": "100"},
            "https://93.184.216.34/v2/voices?page_size=100",
            {"xi-api-key": "api-key"},
        ),
    ],
)
def test_live_catalog_fetches_use_the_public_host_client_and_capped_sender(
    monkeypatch,
    fetcher,
    path,
    api_base,
    expected_url,
    expected_params,
    expected_request_url,
    expected_headers,
):
    calls: list[dict] = []
    clients: list[_FakeClient] = []

    def _make_client():
        client = _FakeClient()
        clients.append(client)
        return client

    async def _send(client, **kwargs):
        calls.append({"client": client, **kwargs})
        return 200, b'{"voices": []}'

    monkeypatch.setattr(provider_http, "create_client", _make_client)
    monkeypatch.setattr(provider_http, "send_capped_request", _send)

    result = asyncio.run(fetcher(path, api_base, "api-key"))

    assert result == {"voices": []}
    assert calls == [
        {
            "client": clients[0],
            "method": "GET",
            "url": expected_url,
            "headers": expected_headers,
            "params": expected_params,
            "json_body": None,
        }
    ]
    request = httpx.Request(
        "GET", calls[0]["url"], params=calls[0]["params"]
    )
    assert str(request.url) == expected_request_url


def test_live_catalog_fetches_accept_public_nat64_provider_addresses(monkeypatch):
    async def fake_getaddrinfo(host, port):
        return [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                6,
                "",
                ("64:ff9b::2208:b8bf", 0),
            ),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("34.8.184.191", 0)),
        ]

    calls: list[dict] = []

    async def _send(client, **kwargs):
        calls.append(kwargs)
        return 200, b'{"voices": []}'

    monkeypatch.setattr(provider_http, "create_client", lambda: _FakeClient())
    monkeypatch.setattr(provider_http, "send_capped_request", _send)

    async def _fetch():
        monkeypatch.setattr(
            asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo
        )
        return await _fetch_elevenlabs(
            "/v1/models", "https://api.elevenlabs.io", "api-key"
        )

    assert asyncio.run(_fetch()) == {"voices": []}
    assert calls[0]["url"] == "https://api.elevenlabs.io/v1/models"


def test_live_catalog_fetches_reject_oversize_provider_responses(monkeypatch):
    async def _send(client, **kwargs):
        raise ResponseTooLargeError()

    monkeypatch.setattr(provider_http, "create_client", lambda: _FakeClient())
    monkeypatch.setattr(provider_http, "send_capped_request", _send)

    with pytest.raises(HTTPException) as raised:
        asyncio.run(
            _fetch_elevenlabs(
                "/v1/models", "https://93.184.216.34/v1", "api-key"
            )
        )

    assert raised.value.status_code == 502
    assert "too large" in raised.value.detail


def test_live_catalog_fetches_keep_provider_http_status_errors(monkeypatch):
    async def _send(client, **kwargs):
        return 429, b""

    monkeypatch.setattr(provider_http, "create_client", lambda: _FakeClient())
    monkeypatch.setattr(provider_http, "send_capped_request", _send)

    with pytest.raises(httpx.HTTPStatusError) as raised:
        asyncio.run(
            _fetch_elevenlabs(
                "/v1/models", "https://93.184.216.34/v1", "api-key"
            )
        )

    assert raised.value.response.status_code == 429


@pytest.mark.parametrize("status_code", [302, 304])
def test_live_catalog_fetches_treat_non_success_statuses_as_errors(
    monkeypatch, status_code
):
    async def _send(client, **kwargs):
        return status_code, b'{"voices": []}'

    monkeypatch.setattr(provider_http, "create_client", lambda: _FakeClient())
    monkeypatch.setattr(provider_http, "send_capped_request", _send)

    with pytest.raises(httpx.HTTPStatusError) as raised:
        asyncio.run(
            _fetch_elevenlabs(
                "/v1/models", "https://93.184.216.34/v1", "api-key"
            )
        )

    assert raised.value.response.status_code == status_code


def test_live_catalog_fetches_map_malformed_json_to_a_fixed_error(monkeypatch):
    async def _send(client, **kwargs):
        return 200, b"not json"

    monkeypatch.setattr(provider_http, "create_client", lambda: _FakeClient())
    monkeypatch.setattr(provider_http, "send_capped_request", _send)

    with pytest.raises(HTTPException) as raised:
        asyncio.run(
            _fetch_elevenlabs(
                "/v1/models", "https://93.184.216.34/v1", "api-key"
            )
        )

    assert raised.value.status_code == 502
    assert raised.value.detail == (
        "The ElevenLabs voice catalog returned an invalid response."
    )


@pytest.mark.parametrize(
    ("error", "expected_detail"),
    [
        (
            UnsafeUrlError("URL resolves to a non-public address."),
            "The ElevenLabs credential address must be a public http(s) address.",
        ),
        (
            httpx.InvalidURL("invalid url"),
            "The ElevenLabs credential address is not a valid provider base URL.",
        ),
    ],
)
def test_live_catalog_fetches_map_connect_time_url_errors_to_400(
    monkeypatch, error, expected_detail
):
    async def _send(client, **kwargs):
        raise error

    monkeypatch.setattr(provider_http, "create_client", lambda: _FakeClient())
    monkeypatch.setattr(provider_http, "send_capped_request", _send)

    with pytest.raises(HTTPException) as raised:
        asyncio.run(
            _fetch_elevenlabs(
                "/v1/models", "https://93.184.216.34/v1", "api-key"
            )
        )

    assert raised.value.status_code == 400
    assert raised.value.detail == expected_detail


def test_catalog_route_rejects_non_public_elevenlabs_credential_addresses(
    monkeypatch,
):
    def _resolve(provider, credential_name, user, **kwargs):
        return CredentialResolution(
            kwargs={
                "api_key": "secret-key",
                "api_base": "http://127.0.0.1:5401/api/vault-credential/list?x=",
            },
            uses_platform_credentials=False,
            credential_name=credential_name,
        )

    def _unexpected_client():
        raise AssertionError(
            "unsafe credential addresses must be rejected before fetching"
        )

    monkeypatch.setattr(service, "resolve_credentials", _resolve)
    monkeypatch.setattr(provider_http, "create_client", _unexpected_client)

    response = _client().get(
        LANGUAGES_PATH,
        params={
            "provider": "elevenlabs",
            "model": "eleven_multilingual_v2",
            "capability": "tts",
            "credential_name": "bad-host-credential",
        },
    )

    assert response.status_code == 400
    assert "ElevenLabs" in response.json()["detail"]
    assert "127.0.0.1" not in response.json()["detail"]
    assert "secret-key" not in response.json()["detail"]


@pytest.mark.parametrize(
    ("provider", "model", "capability", "language"),
    [
        ("openai", "tts-1", "tts", "en"),
        ("azure", "gpt-realtime", "realtime", "en"),
    ],
)
def test_static_providers_never_call_provider_http(
    monkeypatch, provider, model, capability, language
):
    def _unexpected_client():
        raise AssertionError("static providers must not create HTTP clients")

    monkeypatch.setattr(provider_http, "create_client", _unexpected_client)

    languages = _client().get(
        LANGUAGES_PATH,
        params={
            "provider": provider,
            "model": model,
            "capability": capability,
            "credential_name": "bad-host-credential",
        },
    )
    voices = _client().get(
        VOICES_PATH,
        params={
            "provider": provider,
            "model": model,
            "capability": capability,
            "credential_name": "bad-host-credential",
            "language": language,
        },
    )

    assert languages.status_code == 200
    assert voices.status_code == 200
    expected = catalog.static_voices(provider, model, capability)
    assert len(expected) > 0
    assert voices.json()["voices"] == [
        {"id": voice.id, "name": voice.name, "sample": None} for voice in expected
    ]


@pytest.mark.parametrize(
    ("voice", "expected"),
    [("puck", "Puck"), ("voice_abc123", "voice_abc123")],
)
def test_gemini_custom_voice_ids_keep_their_spelling(voice, expected):
    assert canonical_voice("gemini", voice) == expected
