"""OpenAI speech and image calls go through the official OpenAI library, not LiteLLM.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_openai_media_adapter.py -q
"""

from __future__ import annotations

import asyncio
import base64
from types import SimpleNamespace

import httpx
import openai
import pytest
from fastapi import HTTPException

import app.features.litellm.core.litellm_service as service_module
import app.features.litellm.core.openai_media as openai_media
from app.features.litellm.core.litellm_service import litellm_service

KEY = "sk-test-secret-key-1234567890"  # gitleaks:allow
PNG = b"\x89PNG\r\n\x1a\n" + b"image-body"


class _User:
    access_token = "jwt"
    space_id = "space-1"
    env_type = "dev"
    tenant_id = None
    username = "u"


class _FakeClient:
    def __init__(self, *, error=None, images=None, response=None):
        self.calls: list[tuple[str, dict]] = []
        self._errors = list(error) if isinstance(error, list) else [error] * 10 if error else []
        self._images, self._response = images, response
        self.audio = SimpleNamespace(
            transcriptions=SimpleNamespace(create=self._record("transcribe", SimpleNamespace(text="hello there"))),
            speech=SimpleNamespace(create=self._record("speak", SimpleNamespace(content=b"audio-bytes"))),
        )
        self.images = SimpleNamespace(
            generate=self._record("generate", None),
            edit=self._record("edit", None),
        )
        self.responses = SimpleNamespace(create=self._record("respond", None))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    def _record(self, name, default):
        async def call(**kwargs):
            self.calls.append((name, kwargs))
            if self._errors:
                raise self._errors.pop(0)
            if name in ("generate", "edit"):
                return self._images
            if name == "respond":
                return self._response
            return default

        return call


def _status_error(status: int, message: str) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://api.openai.com/v1/audio")
    body = {"error": {"message": message, "type": "invalid_request_error"}}
    return openai.APIStatusError(message, response=httpx.Response(status, json=body, request=request), body=body)


def _bad_request(message: str) -> openai.BadRequestError:
    request = httpx.Request("POST", "https://api.openai.com/v1/images")
    body = {"error": {"message": message}}
    return openai.BadRequestError(message, response=httpx.Response(400, json=body, request=request), body=body)


def _plain_error(status: int, text: str) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://api.openai.com/v1/audio")
    return openai.APIStatusError("raw", response=httpx.Response(status, text=text, request=request), body=text)


def _images_response(**extra):
    return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(PNG).decode())], **extra)


@pytest.fixture
def fake(monkeypatch):
    built: dict = {}

    def install(client: _FakeClient):
        def build(api_key, base_url, timeout):
            built.update({"api_key": api_key, "base_url": base_url, "timeout": timeout})
            return client

        monkeypatch.setattr(openai_media, "build_client", build)
        for name in ("atranscription", "aspeech", "aimage_generation", "aimage_edit", "acompletion"):
            async def refuse(**_kwargs):
                raise AssertionError("LiteLLM must not serve OpenAI")

            monkeypatch.setattr(service_module.litellm, name, refuse)
        monkeypatch.setattr(
            service_module,
            "resolve_credentials",
            lambda provider, name, user, **_kwargs: SimpleNamespace(kwargs={"api_key": KEY, "api_base": "https://proxy.example.com/v1"}, credential_name=name),
        )
        return built

    return install


def test_transcribe_sends_the_recording_and_language_through_the_library(fake):
    client = _FakeClient()
    built = fake(client)

    result = asyncio.run(
        litellm_service.transcribe("openai", "whisper-1", file=b"wav", filename="a.wav", content_type="audio/wav", language="en", user=_User())
    )

    assert result.text == "hello there"
    assert client.calls == [("transcribe", {"model": "whisper-1", "file": ("a.wav", b"wav", "audio/wav"), "language": "en"})]
    assert built == {"api_key": KEY, "base_url": "https://proxy.example.com/v1", "timeout": 600.0}


def test_transcribe_without_a_language_sends_none(fake):
    client = _FakeClient()
    fake(client)

    asyncio.run(litellm_service.transcribe("openai", "whisper-1", file=b"wav", filename="a.wav", content_type="audio/wav", user=_User()))

    assert "language" not in client.calls[0][1]


def test_a_rejected_platform_key_hides_the_speech_model(fake):
    fake(_FakeClient(error=_status_error(401, "bad key")))

    with pytest.raises(HTTPException) as error:
        asyncio.run(litellm_service.transcribe("openai", "whisper-1", file=b"wav", filename="a.wav", content_type="audio/wav", user=_User()))

    assert error.value.status_code == 503


def test_a_speech_error_names_the_reason_without_the_key(fake):
    fake(_FakeClient(error=_status_error(400, f"bad audio for {KEY}")))

    with pytest.raises(HTTPException) as error:
        asyncio.run(litellm_service.transcribe("openai", "whisper-1", file=b"wav", filename="a.wav", content_type="audio/wav", credential_name="mine", user=_User()))

    assert error.value.status_code == 502
    assert "bad audio" in error.value.detail and KEY not in error.value.detail


def test_a_non_json_error_body_is_not_shown_in_a_speech_error(fake):
    fake(_FakeClient(error=_plain_error(500, "<html>internal gateway details</html>")))

    with pytest.raises(HTTPException) as error:
        asyncio.run(litellm_service.transcribe("openai", "whisper-1", file=b"wav", filename="a.wav", content_type="audio/wav", credential_name="mine", user=_User()))

    assert error.value.status_code == 502
    assert "Error code: 500" in error.value.detail
    assert "internal gateway details" not in error.value.detail


def test_synthesize_returns_the_audio_bytes_for_the_same_voice_and_speed(fake):
    client = _FakeClient()
    fake(client)

    audio = asyncio.run(litellm_service.synthesize("openai", "tts-1", input="hi", voice="alloy", speed=1.25, user=_User()))

    assert audio == b"audio-bytes"
    assert client.calls == [("speak", {"model": "tts-1", "input": "hi", "voice": "alloy", "speed": 1.25})]


def test_generate_image_returns_a_data_url_and_token_counts(fake):
    client = _FakeClient(images=_images_response(usage=SimpleNamespace(input_tokens=11, output_tokens=22)))
    built = fake(client)

    result = asyncio.run(
        litellm_service.generate_image("openai", "gpt-image-1", prompt="A lighthouse", size="1024x1024", quality="medium", user=_User())
    )

    assert result.output == "data:image/png;base64," + base64.b64encode(PNG).decode()
    assert (result.mime_type, result.input_tokens, result.output_tokens) == ("image/png", 11, 22)
    assert client.calls == [("generate", {"model": "gpt-image-1", "prompt": "A lighthouse", "n": 1, "size": "1024x1024", "quality": "medium"})]
    assert built["timeout"] == 300.0


def test_edit_sends_one_or_several_references_as_named_files(fake):
    client = _FakeClient(images=_images_response())
    fake(client)

    asyncio.run(litellm_service.generate_image("openai", "gpt-image-1", prompt="Night", reference_images=[PNG], user=_User()))
    asyncio.run(litellm_service.generate_image("openai", "gpt-image-1", prompt="Night", reference_images=[PNG, PNG], user=_User()))

    single, several = client.calls[0][1]["image"], client.calls[1][1]["image"]
    assert client.calls[0][0] == client.calls[1][0] == "edit"
    assert single == ("reference-1.png", PNG, "image/png")
    assert several == [("reference-1.png", PNG, "image/png"), ("reference-2.png", PNG, "image/png")]


def test_an_unsupported_size_or_quality_is_retried_without_them(fake):
    client = _FakeClient(images=_images_response(), error=[_bad_request("size is not supported")])
    fake(client)

    asyncio.run(
        litellm_service.generate_image("openai", "gpt-image-1", prompt="Night", reference_images=[PNG], size="1024x1024", quality="high", user=_User())
    )

    first, second = (call[1] for call in client.calls)
    assert first["size"] == "1024x1024" and first["quality"] == "high"
    assert "size" not in second and "quality" not in second


def test_a_bad_request_without_size_or_quality_is_not_retried(fake):
    client = _FakeClient(error=_bad_request("Invalid image data."))
    fake(client)

    with pytest.raises(HTTPException) as error:
        asyncio.run(litellm_service.generate_image("openai", "gpt-image-1", prompt="Night", user=_User()))

    assert len(client.calls) == 1
    assert error.value.status_code == 502 and "Invalid image data." in error.value.detail


def test_image_analysis_asks_a_vision_model_through_the_responses_api(fake):
    response = SimpleNamespace(
        model_dump=lambda **_kw: {
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "A cat on a mat."}]}],
            "usage": {"input_tokens": 5, "output_tokens": 6},
        }
    )
    client = _FakeClient(response=response)
    built = fake(client)

    result = asyncio.run(
        litellm_service.generate_image("openai", "gpt-4o", prompt="What is this?", operation="analyse", reference_images=[PNG], user=_User())
    )

    assert (result.output, result.text, result.input_tokens, result.output_tokens) == (None, "A cat on a mat.", 5, 6)
    name, kwargs = client.calls[0]
    assert name == "respond" and kwargs["model"] == "gpt-4o" and kwargs["store"] is False
    blocks = kwargs["input"][0]["content"]
    assert blocks[0] == {"type": "input_text", "text": "What is this?"}
    assert blocks[1]["type"] == "input_image" and blocks[1]["image_url"].startswith("data:image/png;base64,")
    assert built["timeout"] == 300.0


def test_a_bad_request_that_is_not_about_size_or_quality_is_not_retried(fake):
    client = _FakeClient(error=_bad_request("Your request was rejected by the safety system."))
    fake(client)

    with pytest.raises(HTTPException):
        asyncio.run(litellm_service.generate_image("openai", "gpt-image-1", prompt="Night", size="1024x1024", user=_User()))

    assert len(client.calls) == 1


def test_an_image_returned_as_a_url_is_fetched_only_through_the_guarded_fetcher(fake, monkeypatch):
    client = _FakeClient(images=SimpleNamespace(data=[SimpleNamespace(b64_json=None, url="https://images.example.com/a.png")]))
    fake(client)
    fetched = []

    async def guarded(url, **_kwargs):
        fetched.append(url)
        return PNG

    monkeypatch.setattr(service_module, "_fetch_image_bytes", guarded)

    result = asyncio.run(litellm_service.generate_image("openai", "dall-e-3", prompt="Night", user=_User()))

    assert fetched == ["https://images.example.com/a.png"]
    assert result.output.startswith("data:image/png;base64,")
