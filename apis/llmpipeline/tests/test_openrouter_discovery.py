"""OpenRouter live model discovery: capability mapping, expiry, filtering and failures.

OpenRouter and the vault are stubbed with an in-memory transport; no network call is made.

Run from ``apis/llmpipeline``:

    venv/bin/python -m pytest tests/test_openrouter_discovery.py -q
"""
from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import date, timedelta
from unittest.mock import patch

import httpx
import pytest
from fastapi import HTTPException

from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_executor import MAX_RESPONSE_BYTES
from app.features.llm_providers.openrouter import discovery as openrouter_discovery
from app.features.llm_providers.openrouter.discovery import create_client
from app.features.litellm.core.credentials import CredentialResolution
from app.features.litellm.core.litellm_service import litellm_service

_YESTERDAY = (date.today() - timedelta(days=1)).isoformat()
_TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def _model(model_id: str, inputs: list[str], outputs: list[str], **extra) -> dict:
    return {
        "id": model_id,
        "name": model_id,
        "context_length": 1000,
        "architecture": {"input_modalities": inputs, "output_modalities": outputs},
        "pricing": {"prompt": "0.000001", "completion": "0.000002"},
        "top_provider": {"max_completion_tokens": 500},
        "supported_parameters": ["tools", "response_format"],
        **extra,
    }


_CATALOG = [
    _model("openai/gpt-4o", ["text", "image", "file"], ["text"]),
    _model("openai/text-embedding-3-small", ["text"], ["embeddings"]),
    _model("bytedance-seed/seed-audio", ["text"], ["speech"]),
    _model("microsoft/azure-llm-speech", ["audio"], ["transcription"]),
    _model("microsoft/mai-image", ["text", "image"], ["image"]),
    _model("heygen/avatar", ["text", "image"], ["video"]),
    _model("cohere/rerank-5", ["text"], ["rerank"]),
    _model("liquid/d1.3", ["text", "image"], ["decisions"]),
    _model("google/nano-banana", ["text", "image"], ["image", "text"]),
    _model("google/lyria", ["text", "image"], ["text", "audio"]),
    _model("google/omni", ["text", "image", "video"], ["text", "video"]),
    _model("old/retired", ["text"], ["text"], expiration_date=_YESTERDAY),
    _model("soon/retiring", ["text"], ["text"], expiration_date=_TOMORROW),
]


class _FakeUser:
    access_token = "fake-jwt"
    env_type = "dev"
    tenant_id = None
    space_id = None


class _Calls:
    requests: list[httpx.Request] = []


def _client(response: httpx.Response | Exception) -> httpx.AsyncClient:
    def _handler(request: httpx.Request) -> httpx.Response:
        _Calls.requests.append(request)
        if isinstance(response, Exception):
            raise response
        return response

    return httpx.AsyncClient(transport=httpx.MockTransport(_handler), follow_redirects=False)


def _respond(status: int = 200, payload=None):
    body = {"data": _CATALOG} if payload is None else payload
    return httpx.Response(status, json=body)


@pytest.fixture(autouse=True)
def _reset_calls():
    _Calls.requests = []


def _discover(response, credential_name="my-key", capability=None, kwargs=None):
    resolution = CredentialResolution(
        kwargs=kwargs if kwargs is not None else {"api_key": "sk-or-test"},
        uses_platform_credentials=False,
        credential_name=credential_name,
    )
    with (
        patch.object(openrouter_discovery, "create_client", lambda: _client(response)),
        patch.object(openrouter_discovery, "resolve_credentials", return_value=resolution),
    ):
        return asyncio.run(
            openrouter_discovery.discover_openrouter_models(credential_name, _FakeUser(), capability)
        )


def _capabilities(models) -> dict[str, str | None]:
    return {m.id: m.capability for m in models}


def test_every_model_kind_gets_its_capability_and_retired_models_are_left_out():
    capabilities = _capabilities(_discover(_respond()))

    assert capabilities == {
        "openai/gpt-4o": "text",
        "openai/text-embedding-3-small": "embedding",
        "bytedance-seed/seed-audio": "tts",
        "microsoft/azure-llm-speech": "stt",
        "microsoft/mai-image": "image_generation",
        "heygen/avatar": "video_generation",
        "cohere/rerank-5": "rerank",
        "liquid/d1.3": "decisions",
        "google/nano-banana": "text",
        "google/lyria": "text",
        "google/omni": "text",
        "soon/retiring": "text",
    }


def test_models_are_sorted_and_carry_modalities_and_limits():
    models = _discover(_respond())
    assert [m.id for m in models] == sorted(m.id for m in models)

    gpt = next(m for m in models if m.id == "openai/gpt-4o")
    assert gpt.provider == "openrouter"
    assert gpt.metadata["supported_modalities"] == ["text", "image", "file"]
    assert gpt.max_input_tokens == 1000
    assert gpt.max_output_tokens == 500
    assert gpt.input_cost_per_token == pytest.approx(0.000001)
    assert gpt.supports_function_calling is True
    assert gpt.supports_vision is True

    banana = next(m for m in models if m.id == "google/nano-banana")
    assert banana.metadata["supported_modalities"] == ["text", "image"]


def test_capability_filter_applies_to_the_live_list():
    models = _discover(_respond(), capability="embedding")
    assert [m.id for m in models] == ["openai/text-embedding-3-small"]


def test_credential_key_and_address_are_used():
    _discover(
        _respond(),
        kwargs={"api_key": "sk-or-test", "api_base": "https://gateway.example.com/api/v1/"},
    )

    request = _Calls.requests[0]
    assert str(request.url) == "https://gateway.example.com/api/v1/models?output_modalities=all"
    assert request.headers["authorization"] == "Bearer sk-or-test"


def test_default_address_is_openrouters_public_one():
    _discover(_respond())
    assert _Calls.requests[0].url.host == "openrouter.ai"
    assert _Calls.requests[0].url.path == "/api/v1/models"


def test_no_credential_reads_the_public_list_without_a_key():
    models = _discover(_respond(), credential_name=None)

    assert models
    assert "authorization" not in _Calls.requests[0].headers


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_key_is_a_400(status):
    with pytest.raises(HTTPException) as error:
        _discover(_respond(status, {"error": {"message": "no"}}))
    assert error.value.status_code == 400


def test_openrouter_error_is_a_502():
    with pytest.raises(HTTPException) as error:
        _discover(_respond(500, {}))
    assert error.value.status_code == 502


def test_unreachable_openrouter_is_a_502():
    with pytest.raises(HTTPException) as error:
        _discover(httpx.ConnectError("down"))
    assert error.value.status_code == 502


def test_unreadable_payload_is_a_502():
    with pytest.raises(HTTPException) as error:
        _discover(httpx.Response(200, content=b"not json"))
    assert error.value.status_code == 502


def test_unexpected_payload_shape_yields_an_empty_list():
    assert _discover(_respond(payload={"data": "nope"})) == []


def test_production_client_caps_and_pins_connections_and_ignores_environment_proxies(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.com:3128")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.com:3128")
    client = create_client()
    assert client.follow_redirects is False
    assert client._mounts == {}
    assert isinstance(client._transport, openrouter_discovery._CappedTransport)
    assert isinstance(client._transport._transport, openrouter_discovery.PublicHostTransport)


@pytest.mark.parametrize(
    "base_url",
    ["http://169.254.169.254/latest", "http://localhost:9000", "https://10.0.0.5/api/v1"],
)
def test_non_public_credential_address_is_refused_by_the_real_client(base_url):
    resolution = CredentialResolution(
        kwargs={"api_key": "sk-or-test", "api_base": base_url},
        uses_platform_credentials=False,
        credential_name="my-key",
    )
    with (
        patch.object(openrouter_discovery, "resolve_credentials", return_value=resolution),
        pytest.raises(HTTPException) as error,
    ):
        asyncio.run(openrouter_discovery.discover_openrouter_models("my-key", _FakeUser()))

    assert error.value.status_code == 400


def test_oversized_model_list_is_a_502():
    too_large = httpx.Response(200, content=b" " * (MAX_RESPONSE_BYTES + 1))
    with pytest.raises(HTTPException) as error:
        _discover(too_large)
    assert error.value.status_code == 502


class _LargeStream(httpx.AsyncByteStream):
    def __init__(self, size: int) -> None:
        self._size = size

    async def __aiter__(self):
        remaining = self._size
        while remaining > 0:
            chunk = b"x" * min(remaining, 64 * 1024)
            remaining -= len(chunk)
            yield chunk

    async def aclose(self) -> None:
        return None


def _capped_client(status: int, size: int):
    response = httpx.Response(status, stream=_LargeStream(size))

    def _handler(request: httpx.Request) -> httpx.Response:
        _Calls.requests.append(request)
        return response

    return httpx.AsyncClient(
        transport=openrouter_discovery._CappedTransport(httpx.MockTransport(_handler)),
        follow_redirects=False,
    )


class _UnreadableStream(httpx.AsyncByteStream):
    closed = False

    async def __aiter__(self):
        raise AssertionError("an error body must not be read")
        yield b""

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.parametrize(("status", "expected"), [(302, 502), (401, 400), (500, 502)])
def test_compressed_error_body_is_closed_without_being_read(status, expected):
    stream = _UnreadableStream()

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, headers={"content-encoding": "gzip"}, stream=stream)

    client = httpx.AsyncClient(
        transport=openrouter_discovery._CappedTransport(httpx.MockTransport(_handler)),
        follow_redirects=False,
    )
    resolution = CredentialResolution(
        kwargs={"api_key": "sk-or-test"},
        uses_platform_credentials=False,
        credential_name="my-key",
    )
    with (
        patch.object(openrouter_discovery, "create_client", lambda: client),
        patch.object(openrouter_discovery, "resolve_credentials", return_value=resolution),
        pytest.raises(HTTPException) as error,
    ):
        asyncio.run(openrouter_discovery.discover_openrouter_models("my-key", _FakeUser()))

    assert error.value.status_code == expected
    assert stream.closed


def test_oversized_model_list_through_the_capped_transport_is_a_502():
    resolution = CredentialResolution(
        kwargs={"api_key": "sk-or-test"},
        uses_platform_credentials=False,
        credential_name="my-key",
    )
    with (
        patch.object(
            openrouter_discovery,
            "create_client",
            lambda: _capped_client(200, MAX_RESPONSE_BYTES + 1),
        ),
        patch.object(openrouter_discovery, "resolve_credentials", return_value=resolution),
        pytest.raises(HTTPException) as error,
    ):
        asyncio.run(openrouter_discovery.discover_openrouter_models("my-key", _FakeUser()))
    assert error.value.status_code == 502
    assert error.value.detail == "OpenRouter returned a model list that is too large."


def test_redirect_is_not_followed_and_is_a_502():
    with pytest.raises(HTTPException) as error:
        _discover(httpx.Response(302, headers={"location": "http://169.254.169.254/"}))
    assert error.value.status_code == 502
    assert len(_Calls.requests) == 1


def test_slow_openrouter_hits_the_overall_deadline_and_is_a_502():
    async def _slow(*_args, **_kwargs):
        await asyncio.sleep(5)

    with (
        patch.object(openrouter_discovery, "_MODELS_DEADLINE_SECONDS", 0.05),
        patch.object(openrouter_discovery, "_read_capped_response", _slow),
        pytest.raises(HTTPException) as error,
    ):
        _discover(_respond())
    assert error.value.status_code == 502


def test_real_client_refuses_redirects():
    assert create_client().follow_redirects is False


def test_models_without_a_known_output_kind_are_left_out():
    models = _discover(_respond(payload={"data": [_model("new/ocr", ["image"], ["ocr"])]}))
    assert models == []


@pytest.mark.parametrize("prompt,completion", [("NaN", "Infinity"), ("-1", "-1")])
def test_non_finite_or_negative_pricing_is_dropped(prompt, completion):
    item = _model("x/y", ["text"], ["text"], pricing={"prompt": prompt, "completion": completion})
    model = _discover(_respond(payload={"data": [item]}))[0]
    assert model.input_cost_per_token is None
    assert model.output_cost_per_token is None


def test_cache_prices_are_carried_when_the_catalog_lists_them():
    pricing = {
        "prompt": "0.000003",
        "completion": "0.000015",
        "input_cache_read": "0.0000003",
        "input_cache_write": "0.00000375",
    }
    item = _model("anthropic/claude", ["text"], ["text"], pricing=pricing)
    model = _discover(_respond(payload={"data": [item]}))[0]
    assert model.cache_read_input_token_cost == 0.0000003
    assert model.metadata["cache_creation_input_token_cost"] == 0.00000375


def test_models_without_cache_prices_have_none():
    model = _discover(_respond(payload={"data": [_model("x/y", ["text"], ["text"])]}))[0]
    assert model.cache_read_input_token_cost is None
    assert "cache_creation_input_token_cost" not in model.metadata


@pytest.mark.parametrize(
    "api_base",
    ["https://example.com:abc/v1", "https://example.com:99999/v1", "https://example.com/v1\x00"],
)
def test_malformed_credential_address_is_a_400(api_base):
    with pytest.raises(HTTPException) as error:
        _discover(_respond(), kwargs={"api_key": "k", "api_base": api_base})
    assert error.value.status_code == 400
    assert error.value.detail == "The OpenRouter credential address is not a valid URL."


def test_non_http_credential_address_is_refused():
    resolution = CredentialResolution(
        kwargs={"api_key": "k", "api_base": "file:///etc/passwd"},
        uses_platform_credentials=False,
        credential_name="my-key",
    )
    with (
        patch.object(openrouter_discovery, "resolve_credentials", return_value=resolution),
        pytest.raises(HTTPException) as error,
    ):
        asyncio.run(openrouter_discovery.discover_openrouter_models("my-key", _FakeUser()))
    assert error.value.status_code == 400


def test_credential_resolution_runs_off_the_event_loop():
    worker_threads = []
    resolution = CredentialResolution(
        kwargs={"api_key": "sk-or-test"},
        uses_platform_credentials=False,
        credential_name="my-key",
    )

    def _resolve(*_args, **_kwargs):
        worker_threads.append(threading.get_ident())
        return resolution

    with (
        patch.object(openrouter_discovery, "create_client", lambda: _client(_respond())),
        patch.object(openrouter_discovery, "resolve_credentials", _resolve),
    ):
        asyncio.run(openrouter_discovery.discover_openrouter_models("my-key", _FakeUser()))

    assert worker_threads and worker_threads[0] != threading.get_ident()


def test_service_routes_openrouter_to_live_discovery_and_never_the_catalog():
    user = User(user_id=uuid.uuid4(), username="u", email="u@example.com", roles=["User"], tenant_id=uuid.uuid4())

    async def _live(credential_name, passed_user, capability=None):
        assert (credential_name, passed_user, capability) == ("my-key", user, "text")
        return []

    with patch("app.features.litellm.core.litellm_service.discover_openrouter_models", _live):
        assert asyncio.run(
            litellm_service.list_models("openrouter", "text", credential_name="my-key", user=user)
        ) == []


def test_service_requires_a_user_for_openrouter():
    with pytest.raises(HTTPException) as error:
        asyncio.run(litellm_service.list_models("openrouter", credential_name="my-key"))
    assert error.value.status_code == 400
