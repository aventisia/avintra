"""LiteLLM image generate/edit/analyse wiring tests for #717.

The LiteLLM transport is stubbed: no network, no provider credentials, and no
vault call. The tests exercise the llmpipeline boundary the Studio Image AI node
and the flow runner depend on: the canonical ``POST /v2/llm/images/generate``
route, its ``credential_name`` trimming, operation routing (generate vs
analyse), edit selection by reference presence, the reference MIME allow-list,
the inline data-URL response contract, and the absence of a platform-credit leg.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_litellm_image_wiring.py -q
"""
from __future__ import annotations

import asyncio
import base64
import ipaddress
import uuid
from types import SimpleNamespace

import httpx
import jwt
import pytest
from fastapi import FastAPI, HTTPException
from starlette.testclient import TestClient

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.custom_tools.url_guard import UnsafeUrlError
from app.features.litellm.core import litellm_service as litellm_service_module
from app.features.litellm.core.litellm_service import ImageResult, litellm_service
from app.features.litellm.core.provider_registry import CAPABILITY_BY_MODE
from app.features.litellm.core.schemas import ImageRequest, ImageResponse
from app.features.litellm.images import litellm_image_provider as image_provider_module
from app.features.litellm.images import routes as image_routes
from app.features.litellm.images.litellm_image_provider import LiteLLMImageProvider
from app.features.litellm.router import router as litellm_router

PATH = "/v2/llm/images/generate"

# A minimal PNG signature; only these bytes are asserted, never decoded.
FIXED_IMAGE = b"\x89PNG\r\n\x1a\n" + b"image-body"
FIXED_PNG_DATA_URL = "data:image/png;base64," + base64.b64encode(FIXED_IMAGE).decode("utf-8")


def _user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="image-tester",
        email="image-tester@example.com",
        roles=["User"],
        tenant_id=uuid.uuid4(),
    )


def _access_token() -> str:
    audience = f"https://{settings.APP_BASE_URL}"
    payload = {
        "uid": str(uuid.uuid4()),
        "uname": "image-tester",
        "email": "image-tester@example.com",
        "tntid": str(uuid.uuid4()),
        "http://schemas.microsoft.com/ws/2008/06/identity/claims/role": ["User"],
        "aud": audience,
        "iss": audience,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS512")


def _byok_request(**overrides) -> ImageRequest:
    fields = {
        "provider": "openai",
        "model": "gpt-image-1",
        "prompt": "A lighthouse at dusk",
        "credential_name": "workspace-credential",
    }
    fields.update(overrides)
    return ImageRequest(**fields)


def test_image_capabilities_are_mapped():
    assert CAPABILITY_BY_MODE["image_generation"] == "image_generation"
    assert CAPABILITY_BY_MODE["image_edit"] == "image_edit"


def test_route_is_mounted_on_the_litellm_router():
    app = FastAPI()
    app.include_router(litellm_router)
    assert PATH in app.openapi()["paths"]


def test_generate_without_reference_images_uses_generation(monkeypatch):
    captured: dict = {}

    async def _generate_image(provider, model, **kwargs):
        captured.update({"provider": provider, "model": model, **kwargs})
        return ImageResult(FIXED_PNG_DATA_URL, "image/png", None)

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)

    response = asyncio.run(LiteLLMImageProvider().generate(_byok_request(), _user()))

    assert response.output == FIXED_PNG_DATA_URL
    assert response.mime_type == "image/png"
    assert response.status == "completed"
    assert response.credential_name == "workspace-credential"
    assert captured["prompt"] == "A lighthouse at dusk"
    assert captured["operation"] == "generate"
    assert captured["reference_images"] == []
    assert captured["size"] is None
    assert captured["quality"] is None


def test_text_answer_passes_through_the_response(monkeypatch):
    captured: dict = {}

    async def _generate_image(provider, model, **kwargs):
        captured.update(kwargs)
        return ImageResult(None, None, "The image shows a cat.")

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)

    response = asyncio.run(
        LiteLLMImageProvider().generate(
            _byok_request(prompt="What is in this image?", operation="analyse"), _user()
        )
    )

    assert captured["operation"] == "analyse"
    assert response.text == "The image shows a cat."
    assert response.output is None
    assert response.mime_type is None


def test_token_usage_passes_through_the_response(monkeypatch):
    async def _generate_image(provider, model, **kwargs):
        return ImageResult(FIXED_PNG_DATA_URL, "image/png", None, 12, 34)

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)

    response = asyncio.run(LiteLLMImageProvider().generate(_byok_request(), _user()))

    assert response.input_tokens == 12
    assert response.output_tokens == 34


def test_reference_images_switch_the_request_to_editing(monkeypatch):
    captured: dict = {}

    async def _generate_image(provider, model, **kwargs):
        captured.update(kwargs)
        return ImageResult(FIXED_PNG_DATA_URL, "image/png", None)

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)

    request = _byok_request(
        prompt="Make it night",
        reference_images=[FIXED_PNG_DATA_URL],
        size="1024x1024",
        quality="high",
    )
    asyncio.run(LiteLLMImageProvider().generate(request, _user()))

    assert captured["reference_images"] == [FIXED_IMAGE]
    assert captured["size"] == "1024x1024"
    assert captured["quality"] == "high"


def test_unsupported_reference_image_type_is_rejected():
    request = _byok_request(
        reference_images=["data:image/gif;base64," + base64.b64encode(FIXED_IMAGE).decode("utf-8")]
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(request, _user()))

    assert error.value.status_code == 400
    assert "Unsupported reference image type 'image/gif'" in error.value.detail
    assert "PNG, JPEG or WebP" in error.value.detail


def test_https_reference_url_is_fetched_and_forwarded(monkeypatch):
    fetched: list[tuple[str, str]] = []

    async def _fetch(url, *, subject="provider image"):
        fetched.append((url, subject))
        return FIXED_IMAGE

    monkeypatch.setattr(image_provider_module, "_fetch_image_bytes", _fetch)

    async def _generate_image(provider, model, **kwargs):
        return ImageResult(FIXED_PNG_DATA_URL, "image/png", None)

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)
    request = _byok_request(reference_images=["https://cdn.example/photo.png"])

    asyncio.run(LiteLLMImageProvider().generate(request, _user()))

    assert fetched == [("https://cdn.example/photo.png", "reference image")]


def test_non_https_reference_url_is_rejected():
    request = _byok_request(reference_images=["http://example.com/photo.png"])

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(request, _user()))

    assert error.value.status_code == 400
    assert error.value.detail == "Only https:// image URLs are accepted as references."


def test_reference_url_content_must_be_png_jpeg_or_webp(monkeypatch):
    async def _fetch(url, *, subject="provider image"):
        return b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"

    monkeypatch.setattr(image_provider_module, "_fetch_image_bytes", _fetch)
    request = _byok_request(reference_images=["https://cdn.example/logo"])

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(request, _user()))

    assert error.value.status_code == 400
    assert error.value.detail == image_provider_module.IMAGE_REFERENCE_CONTENT_MESSAGE


def test_image_requests_require_workspace_credentials():
    request = _byok_request(credential_name="   ")

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(request, _user()))

    assert error.value.status_code == 400
    assert "workspace credentials" in error.value.detail


def test_provider_errors_surface_as_readable_detail(monkeypatch):
    async def _generate_image(*args, **kwargs):
        raise RuntimeError("content policy violation")

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(_byok_request(), _user()))

    assert error.value.status_code == 502
    assert "content policy violation" in error.value.detail


def test_no_platform_credit_path_exists(monkeypatch):
    # The capability is BYOK-only: it must not import the platform-credit helpers,
    # and an unmapped image model posts no usage entry at all.
    assert not hasattr(image_provider_module, "post_credit_usage")
    assert not hasattr(image_provider_module, "check_sufficient_credits")

    posted: list = []
    monkeypatch.setattr(
        image_provider_module, "post_byok_usage", lambda *args, **kwargs: posted.append(args)
    )

    async def _generate_image(*args, **kwargs):
        return ImageResult(FIXED_PNG_DATA_URL, "image/png", None)

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)

    asyncio.run(LiteLLMImageProvider().generate(_byok_request(), _user()))

    assert posted == []


def test_service_normalizes_inline_b64_output_to_a_data_url(monkeypatch):
    async def _aimage_generation(**kwargs):
        return SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(FIXED_IMAGE).decode("utf-8"))]
        )

    monkeypatch.setattr(litellm_service_module.litellm, "aimage_generation", _aimage_generation)

    output, mime_type, text, _, _ = asyncio.run(
        litellm_service.generate_image(
            "azure",
            "gpt-image-1",
            prompt="A lighthouse at dusk",
            user=_user(),
        )
    )

    assert output == FIXED_PNG_DATA_URL
    assert mime_type == "image/png"
    assert text is None


def test_service_reuses_the_edit_call_when_references_exist(monkeypatch):
    captured: dict = {}

    async def _aimage_edit(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(FIXED_IMAGE).decode("utf-8"))]
        )

    async def _aimage_generation(**kwargs):
        raise AssertionError("generation must not run when references are supplied")

    monkeypatch.setattr(litellm_service_module.litellm, "aimage_edit", _aimage_edit)
    monkeypatch.setattr(litellm_service_module.litellm, "aimage_generation", _aimage_generation)

    asyncio.run(
        litellm_service.generate_image(
            "azure",
            "gpt-image-1",
            prompt="Make it night",
            reference_images=[FIXED_IMAGE],
            user=_user(),
        )
    )

    assert captured["image"] == FIXED_IMAGE
    assert captured["model"].endswith("gpt-image-1")
    assert "drop_params" not in captured


def test_edit_retries_without_size_and_quality_when_unsupported(monkeypatch):
    calls: list[dict] = []

    async def _aimage_edit(**kwargs):
        calls.append(dict(kwargs))
        if len(calls) == 1:
            raise litellm_service_module.litellm.UnsupportedParamsError(
                message="size is not supported",
                model="gpt-image-1",
            )
        return SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(FIXED_IMAGE).decode("utf-8"))]
        )

    monkeypatch.setattr(litellm_service_module.litellm, "aimage_edit", _aimage_edit)

    asyncio.run(
        litellm_service.generate_image(
            "azure",
            "gpt-image-1",
            prompt="Make it night",
            reference_images=[FIXED_IMAGE],
            size="1024x1024",
            quality="medium",
            user=_user(),
        )
    )

    assert "drop_params" not in calls[0]
    assert calls[0]["size"] == "1024x1024"
    assert calls[0]["quality"] == "medium"
    assert "drop_params" not in calls[1]
    assert "size" not in calls[1]
    assert "quality" not in calls[1]


def test_conversational_gemini_returns_text_and_image(monkeypatch):
    captured: dict = {}

    async def _acompletion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="A cat on a mat.",
                        images=[{"image_url": {"url": FIXED_PNG_DATA_URL}}],
                    )
                )
            ]
        )

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    output, mime_type, text, _, _ = asyncio.run(
        litellm_service.generate_image(
            "gemini",
            "gemini-2.5-flash-image",
            prompt="Generate a cat on a mat",
            reference_images=[FIXED_IMAGE],
            user=_user(),
        )
    )

    assert output == FIXED_PNG_DATA_URL
    assert mime_type == "image/png"
    assert text == "A cat on a mat."
    assert captured["modalities"] == ["image", "text"]
    content = captured["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "Generate a cat on a mat"}
    assert content[1]["image_url"]["url"] == FIXED_PNG_DATA_URL


def test_analyse_on_a_conversational_model_returns_text_only(monkeypatch):
    captured: dict = {}

    async def _acompletion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=7, completion_tokens=3),
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="It is a dog.", images=[])
                )
            ],
        )

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    output, mime_type, text, input_tokens, output_tokens = asyncio.run(
        litellm_service.generate_image(
            "gemini",
            "gemini-2.5-flash-image",
            prompt="What is in this image?",
            operation="analyse",
            user=_user(),
        )
    )

    assert output is None
    assert mime_type is None
    assert text == "It is a dog."
    assert captured["modalities"] == ["image", "text"]
    assert input_tokens == 7
    assert output_tokens == 3


def test_analyse_drops_an_image_the_conversational_model_also_returns(monkeypatch):
    async def _acompletion(**kwargs):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="A red circle.",
                        images=[{"image_url": {"url": FIXED_PNG_DATA_URL}}],
                    )
                )
            ],
        )

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    output, _, text, _, _ = asyncio.run(
        litellm_service.generate_image(
            "gemini",
            "gemini-2.5-flash-image",
            prompt="What is in this image?",
            operation="analyse",
            user=_user(),
        )
    )

    assert output is None
    assert text == "A red circle."


def test_generate_requires_an_image_from_a_conversational_model(monkeypatch):
    async def _acompletion(**kwargs):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="I cannot draw that.", images=[])
                )
            ],
        )

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            litellm_service.generate_image(
                "gemini",
                "gemini-2.5-flash-image",
                prompt="A lighthouse at dusk",
                operation="generate",
                user=_user(),
            )
        )

    assert error.value.status_code == 400
    assert "returned no image" in error.value.detail


@pytest.mark.parametrize(
    "prompt",
    [
        "A lighthouse at dusk",
        "Caption this image",
        "Compare these two images",
        "What is in this image?",
    ],
)
def test_generate_on_a_conversational_model_requests_both_modalities(monkeypatch, prompt):
    """Generate asks for text and image; the selected operation, not the prompt, decides."""
    captured: dict = {}

    async def _acompletion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="Some answer.",
                        images=[{"image_url": {"url": FIXED_PNG_DATA_URL}}],
                    )
                )
            ],
        )

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    asyncio.run(
        litellm_service.generate_image(
            "gemini",
            "gemini-2.5-flash-image",
            prompt=prompt,
            operation="generate",
            user=_user(),
        )
    )

    assert captured["modalities"] == ["image", "text"]


def test_image_only_model_forwards_generate_prompt_to_generation(monkeypatch):
    """Pure image models run a generate prompt as image generation."""
    captured: dict = {}

    async def _aimage_generation(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(FIXED_IMAGE).decode("utf-8"))]
        )

    async def _acompletion(**kwargs):
        raise AssertionError("pure image models must not use chat completions")

    monkeypatch.setattr(litellm_service_module.litellm, "aimage_generation", _aimage_generation)
    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    result = asyncio.run(
        litellm_service.generate_image(
            "azure",
            "gpt-image-1",
            prompt="A lighthouse at dusk",
            user=_user(),
        )
    )

    assert result.output == FIXED_PNG_DATA_URL
    assert captured["prompt"] == "A lighthouse at dusk"


def test_generate_with_a_question_prompt_still_draws(monkeypatch):
    """The selected Generate operation wins even when the prompt reads like a question."""
    captured: dict = {}

    async def _aimage_generation(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(FIXED_IMAGE).decode("utf-8"))]
        )

    async def _acompletion(**kwargs):
        raise AssertionError("pure image models must not use chat completions")

    monkeypatch.setattr(litellm_service_module.litellm, "aimage_generation", _aimage_generation)
    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    result = asyncio.run(
        litellm_service.generate_image(
            "azure",
            "gpt-image-1",
            prompt="Describe a futuristic city skyline",
            operation="generate",
            user=_user(),
        )
    )

    assert result.output == FIXED_PNG_DATA_URL
    assert captured["prompt"] == "Describe a futuristic city skyline"


def test_analyse_on_a_pure_image_model_is_rejected(monkeypatch):
    """Analyse on a pure image model fails fast instead of echoing the image."""

    async def _aimage_generation(**kwargs):
        raise AssertionError("analyse must not reach image generation")

    async def _aimage_edit(**kwargs):
        raise AssertionError("analyse must not reach image edit")

    async def _acompletion(**kwargs):
        raise AssertionError("pure image models must not use chat completions")

    monkeypatch.setattr(litellm_service_module.litellm, "aimage_generation", _aimage_generation)
    monkeypatch.setattr(litellm_service_module.litellm, "aimage_edit", _aimage_edit)
    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            litellm_service.generate_image(
                "openai",
                "gpt-image-2-2026-04-21",
                prompt="What is in this image?",
                operation="analyse",
                reference_images=[FIXED_IMAGE],
                user=_user(),
            )
        )

    assert error.value.status_code == 400
    assert "only creates or edits images" in error.value.detail


def test_analyse_on_a_text_model_without_vision_is_rejected(monkeypatch):
    async def _acompletion(**kwargs):
        raise AssertionError("a non-vision text model must not receive images")

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            litellm_service.generate_image(
                "openai",
                "gpt-3.5-turbo",
                prompt="What is in this image?",
                operation="analyse",
                reference_images=[FIXED_IMAGE],
                user=_user(),
            )
        )

    assert error.value.status_code == 400
    assert "cannot read images" in error.value.detail


def test_generate_on_a_text_model_is_rejected(monkeypatch):
    async def _acompletion(**kwargs):
        raise AssertionError("a text model must not be asked to draw")

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            litellm_service.generate_image(
                "openai",
                "gpt-4o",
                prompt="A lighthouse at dusk",
                operation="generate",
                user=_user(),
            )
        )

    assert error.value.status_code == 400
    assert "cannot create or edit images" in error.value.detail


def test_text_vision_model_answers_without_image_modality(monkeypatch):
    """Analyse on a text-capability vision model answers via chat text only."""
    captured: dict = {}

    async def _acompletion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=6),
            choices=[SimpleNamespace(message=SimpleNamespace(content="A cat on a mat."))],
        )

    async def _aimage_generation(**kwargs):
        raise AssertionError("text vision models must not use image generation")

    async def _aimage_edit(**kwargs):
        raise AssertionError("text vision models must not use image edit")

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)
    monkeypatch.setattr(litellm_service_module.litellm, "aimage_generation", _aimage_generation)
    monkeypatch.setattr(litellm_service_module.litellm, "aimage_edit", _aimage_edit)

    result = asyncio.run(
        litellm_service.generate_image(
            "azure",
            "gpt-4o",
            prompt="What is in this image?",
            operation="analyse",
            reference_images=[FIXED_IMAGE],
            user=_user(),
        )
    )

    assert result.output is None
    assert result.text == "A cat on a mat."
    assert result.input_tokens == 5
    assert result.output_tokens == 6
    assert "modalities" not in captured
    content = captured["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "What is in this image?"}
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_conversational_gemini_forwards_size_in_every_provider_schema(monkeypatch):
    captured: dict = {}

    async def _acompletion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="A cat on a mat.",
                        images=[{"image_url": {"url": FIXED_PNG_DATA_URL}}],
                    )
                )
            ]
        )

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    asyncio.run(
        litellm_service.generate_image(
            "gemini",
            "gemini-2.5-flash-image",
            prompt="Generate a cat on a mat",
            size="1536x1024",
            quality="high",
            user=_user(),
        )
    )

    assert captured["size"] == "1536x1024"
    assert captured["quality"] == "high"
    assert captured["imageConfig"] == {"aspectRatio": "3:2", "imageSize": "4K"}
    assert captured["aspectRatio"] == "3:2"
    assert captured["imageSize"] == "4K"
    assert captured["drop_params"] is True


def test_conversational_text_parts_list_is_kept(monkeypatch):
    async def _acompletion(**kwargs):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=[{"type": "text", "text": "A cat"}, {"type": "text", "text": "on a mat."}],
                        images=[],
                    )
                )
            ]
        )

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)

    output, mime_type, text, _, _ = asyncio.run(
        litellm_service.generate_image(
            "gemini",
            "gemini-2.5-flash-image",
            prompt="What is in this image?",
            operation="analyse",
            user=_user(),
        )
    )

    assert output is None
    assert text == "A cat on a mat."


def test_service_fetches_url_output_inline(monkeypatch):
    async def _fetch_image_bytes(url: str) -> bytes:
        assert url == "https://provider.example/image.png"
        return FIXED_IMAGE

    monkeypatch.setattr(litellm_service_module, "_fetch_image_bytes", _fetch_image_bytes)

    response = SimpleNamespace(data=[SimpleNamespace(url="https://provider.example/image.png")])
    raw = asyncio.run(litellm_service_module._first_image_bytes(response))

    assert raw == FIXED_IMAGE


def test_route_trims_credential_name_and_returns_the_image(monkeypatch):
    captured: dict = {}

    async def _generate(self, req, user):
        captured["credential_name"] = req.credential_name
        captured["user"] = user
        return ImageResponse(
            provider=req.provider,
            model=req.model,
            output=FIXED_PNG_DATA_URL,
            mime_type="image/png",
            status="completed",
            credential_name=req.credential_name,
        )

    monkeypatch.setattr(LiteLLMImageProvider, "generate", _generate)

    app = FastAPI()
    app.include_router(image_routes.router)

    with TestClient(app) as client:
        client.cookies.set("AccessToken", _access_token())
        response = client.post(
            PATH,
            json={
                "provider": "openai",
                "model": "gpt-image-1",
                "prompt": "A lighthouse at dusk",
                "credential_name": "  padded  ",
            },
        )

    assert response.status_code == 200
    assert captured["credential_name"] == "padded"
    body = response.json()
    assert body["output"] == FIXED_PNG_DATA_URL
    assert body["mime_type"] == "image/png"
    assert body["status"] == "completed"
    assert body["credential_name"] == "padded"


def test_route_forwards_the_selected_operation(monkeypatch):
    captured: dict = {}

    async def _generate(self, req, user):
        captured["operation"] = req.operation
        return ImageResponse(provider=req.provider, model=req.model, text="A cat.")

    monkeypatch.setattr(LiteLLMImageProvider, "generate", _generate)

    app = FastAPI()
    app.include_router(image_routes.router)

    with TestClient(app) as client:
        client.cookies.set("AccessToken", _access_token())
        response = client.post(
            PATH,
            json={
                "provider": "openai",
                "model": "gpt-4o",
                "prompt": "What is in this image?",
                "operation": "analyse",
                "credential_name": "workspace-credential",
            },
        )

    assert response.status_code == 200
    assert captured["operation"] == "analyse"


def test_route_rejects_an_unknown_operation(monkeypatch):
    async def _generate(self, req, user):
        raise AssertionError("an unknown operation must not reach the provider")

    monkeypatch.setattr(LiteLLMImageProvider, "generate", _generate)

    app = FastAPI()
    app.include_router(image_routes.router)

    with TestClient(app) as client:
        client.cookies.set("AccessToken", _access_token())
        response = client.post(
            PATH,
            json={
                "provider": "openai",
                "model": "gpt-image-1",
                "prompt": "A lighthouse at dusk",
                "operation": "moderate",
                "credential_name": "workspace-credential",
            },
        )

    assert response.status_code == 422


PUBLIC_ADDRESS = ipaddress.ip_address("93.184.216.34")


def _install_mock_image_transport(monkeypatch, handler):
    """Route the guarded fetch through an in-memory transport, never the network."""

    async def _resolve_public(_host):
        return [PUBLIC_ADDRESS]

    monkeypatch.setattr(litellm_service_module, "resolve_public_addresses_async", _resolve_public)
    monkeypatch.setattr(
        litellm_service_module,
        "PublicHostTransport",
        lambda **_kwargs: httpx.MockTransport(handler),
    )


def test_fetch_image_rejects_non_https_without_touching_the_network(monkeypatch):
    async def _no_resolve(_host):
        raise AssertionError("DNS resolution must not run for a non-https URL")

    def _no_transport(**_kwargs):
        raise AssertionError("a transport must not be built for a non-https URL")

    monkeypatch.setattr(litellm_service_module, "resolve_public_addresses_async", _no_resolve)
    monkeypatch.setattr(litellm_service_module, "PublicHostTransport", _no_transport)

    with pytest.raises(UnsafeUrlError) as error:
        asyncio.run(litellm_service_module._fetch_image_bytes("http://provider.example/image.png"))

    assert "https" in str(error.value).lower()


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/image.png",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.1.2.3/image.png",
        "https://[::1]/image.png",
    ],
)
def test_fetch_image_rejects_private_and_metadata_hosts(url):
    with pytest.raises(UnsafeUrlError) as error:
        asyncio.run(litellm_service_module._fetch_image_bytes(url))

    assert "non-public address" in str(error.value)


def test_fetch_image_rejects_unresolvable_host(monkeypatch):
    async def _deny(host):
        raise UnsafeUrlError(f"Unable to resolve host '{host}'.")

    monkeypatch.setattr(litellm_service_module, "resolve_public_addresses_async", _deny)

    with pytest.raises(UnsafeUrlError) as error:
        asyncio.run(litellm_service_module._fetch_image_bytes("https://missing.example/image.png"))

    assert "missing.example" in str(error.value)


def test_fetch_image_streams_a_public_https_url(monkeypatch):
    seen: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=FIXED_IMAGE)

    _install_mock_image_transport(monkeypatch, _handler)

    assert (
        asyncio.run(litellm_service_module._fetch_image_bytes("https://cdn.example/image.png"))
        == FIXED_IMAGE
    )
    assert seen == ["https://cdn.example/image.png"]


def test_fetch_image_rejects_a_body_over_the_cap(monkeypatch):
    oversized = b"x" * (litellm_service_module._MAX_IMAGE_BYTES + 1)

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized)

    _install_mock_image_transport(monkeypatch, _handler)

    with pytest.raises(UnsafeUrlError) as error:
        asyncio.run(litellm_service_module._fetch_image_bytes("https://cdn.example/big.png"))

    assert "10 MB" in str(error.value)


def test_fetch_image_follows_a_bounded_https_redirect(monkeypatch):
    seen: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path == "/start.png":
            return httpx.Response(302, headers={"Location": "/final.png"})
        return httpx.Response(200, content=FIXED_IMAGE)

    _install_mock_image_transport(monkeypatch, _handler)

    assert (
        asyncio.run(litellm_service_module._fetch_image_bytes("https://cdn.example/start.png"))
        == FIXED_IMAGE
    )
    assert seen == [
        "https://cdn.example/start.png",
        "https://cdn.example/final.png",
    ]


def test_fetch_image_caps_the_redirect_chain(monkeypatch):
    requests: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://cdn.example/loop.png"})

    _install_mock_image_transport(monkeypatch, _handler)

    with pytest.raises(UnsafeUrlError) as error:
        asyncio.run(litellm_service_module._fetch_image_bytes("https://cdn.example/loop.png"))

    assert "too many times" in str(error.value)
    assert len(requests) == litellm_service_module._IMAGE_FETCH_MAX_REDIRECTS + 1


def test_empty_prompt_is_rejected_with_the_shared_message():
    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(_byok_request(prompt="   "), _user()))

    assert error.value.status_code == 400
    assert error.value.detail == "Enter a prompt first."


def test_more_than_four_references_is_rejected():
    request = _byok_request(reference_images=[FIXED_PNG_DATA_URL] * 5)

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(request, _user()))

    assert error.value.status_code == 400
    assert "up to 4 reference images" in error.value.detail


def test_reference_total_over_10mb_is_rejected(monkeypatch):
    big = FIXED_IMAGE + b"x" * (10 * 1024 * 1024)

    async def _load(_reference):
        return big

    monkeypatch.setattr(image_provider_module, "load_reference_image", _load)

    request = _byok_request(reference_images=[FIXED_PNG_DATA_URL])

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(request, _user()))

    assert error.value.status_code == 400
    assert "combined size of 10 MB" in error.value.detail


def test_unsupported_size_and_quality_fail_fast():
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            LiteLLMImageProvider().generate(_byok_request(size="1792x1024"), _user())
        )
    assert error.value.status_code == 400
    assert "Unsupported image size" in error.value.detail

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            LiteLLMImageProvider().generate(_byok_request(quality="hd"), _user())
        )
    assert error.value.status_code == 400
    assert "Unsupported image quality" in error.value.detail


def test_auto_size_maps_to_the_model_default(monkeypatch):
    captured: dict = {}

    async def _generate_image(provider, model, **kwargs):
        captured.update(kwargs)
        return ImageResult(FIXED_PNG_DATA_URL, "image/png", None)

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)

    response = asyncio.run(
        LiteLLMImageProvider().generate(_byok_request(size="auto", quality=""), _user())
    )

    assert captured["size"] is None
    assert captured["quality"] is None
    assert response.size is None
    assert response.quality is None


def test_size_and_quality_echo_the_request_for_any_provider(monkeypatch):
    captured: dict = {}

    async def _generate_image(provider, model, **kwargs):
        captured.update(kwargs)
        return ImageResult(FIXED_PNG_DATA_URL, "image/png", None)

    monkeypatch.setattr(litellm_service, "generate_image", _generate_image)

    response = asyncio.run(
        LiteLLMImageProvider().generate(
            _byok_request(
                provider="gemini",
                model="gemini-2.5-flash-image",
                size="1024x1024",
                quality="high",
            ),
            _user(),
        )
    )

    assert captured["size"] == "1024x1024"
    assert captured["quality"] == "high"
    assert response.size == "1024x1024"
    assert response.quality == "high"


def test_strict_base64_is_rejected():
    bad = "data:image/png;base64,!!!not-base64!!!"

    with pytest.raises(HTTPException) as error:
        asyncio.run(LiteLLMImageProvider().generate(_byok_request(reference_images=[bad]), _user()))

    assert error.value.status_code == 400
    assert "not valid base64" in error.value.detail


def test_service_returns_image_token_usage(monkeypatch):
    async def _aimage_generation(**kwargs):
        return SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(FIXED_IMAGE).decode("utf-8"))],
            usage=SimpleNamespace(input_tokens=11, output_tokens=22),
        )

    monkeypatch.setattr(litellm_service_module.litellm, "aimage_generation", _aimage_generation)

    result = asyncio.run(
        litellm_service.generate_image(
            "azure",
            "gpt-image-1",
            prompt="A lighthouse",
            user=_user(),
        )
    )

    assert result.input_tokens == 11
    assert result.output_tokens == 22


def test_service_passes_size_and_quality_with_drop_params(monkeypatch):
    captured: dict = {}

    async def _aimage_generation(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(FIXED_IMAGE).decode("utf-8"))]
        )

    monkeypatch.setattr(litellm_service_module.litellm, "aimage_generation", _aimage_generation)

    asyncio.run(
        litellm_service.generate_image(
            "azure",
            "gpt-image-1",
            prompt="A lighthouse",
            size="1024x1024",
            quality="medium",
            user=_user(),
        )
    )

    assert captured["size"] == "1024x1024"
    assert captured["quality"] == "medium"
    assert captured["drop_params"] is True
    assert captured["timeout"] == litellm_service_module._IMAGE_REQUEST_TIMEOUT_SECONDS
