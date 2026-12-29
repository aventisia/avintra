# Thin wrapper around LiteLLM for the LiteLLM feature.
#
# Responsibilities:
#   - Build the LiteLLM model string via the registry.
#   - Call `litellm.acompletion` / `litellm.aembedding`; speech uses the
#     OpenAI and ElevenLabs SDKs, and `litellm.atranscription` /
#     `litellm.aspeech` otherwise.
#   - Normalize LiteLLM/provider exceptions into HTTPException.
#
# Credential resolution (env vs BYOK) lives in `core/credentials.py` and is
# shared by every capability folder.
from __future__ import annotations

import asyncio
import base64
from typing import NamedTuple
from urllib.parse import urljoin, urlparse

import httpx
import litellm
from fastapi import HTTPException

from app.core.config import settings
from app.core.logger import log_exception, logger
from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_executor import PublicHostTransport
from app.features.custom_tools.url_guard import UnsafeUrlError, resolve_public_addresses_async
from app.features.elevenlabs_provider import sdk as elevenlabs_sdk
from app.utils.errors import friendly_error, redact_secrets, short_provider_reason

from . import openai_media
from .credentials import is_byok, resolve_credentials
from .ollama_discovery import discover_ollama_models
from app.features.llm_providers.openrouter.discovery import OPENROUTER_PROVIDER, discover_openrouter_models
from .provider_registry import (
    OLLAMA_PROVIDERS,
    build_litellm_model,
    capability_for_model,
    model_metadata,
    normalize_provider,
    strip_catalog_prefix,
)
from .schemas import (
    IMAGE_ANALYSE_EMPTY_MESSAGE,
    IMAGE_GENERATE_EMPTY_MESSAGE,
    IMAGE_GENERATE_TEXT_MODEL_MESSAGE,
    IMAGE_TEXT_NO_VISION_MESSAGE,
    IMAGE_TEXT_TASK_MESSAGE,
    EmbeddingRequest,
    LLMGenerationRequest,
    ModelInfo,
    ProviderInfo,
)

_PLATFORM_KEY_REJECTED_STATUSES = (401, 402, 403, 429)
_IMAGE_FETCH_TIMEOUT_SECONDS = 60.0
_IMAGE_FETCH_MAX_REDIRECTS = 3
_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_IMAGE_REQUEST_TIMEOUT_SECONDS = openai_media.IMAGE_REQUEST_TIMEOUT_SECONDS
_IMAGE_CONCRETE_SIZES = ("1024x1024", "1536x1024", "1024x1536")
_IMAGE_CONCRETE_QUALITIES = ("low", "medium", "high")

# Provider-neutral size/quality plus each provider's native keys. LiteLLM maps
# `size` for image_generation/image_edit calls (Gemini becomes imageConfig),
# while chat completions only keep what the provider understands, so every
# schema is sent and `drop_params` drops the rest.
_OPENAI_SIZE_TO_GEMINI_ASPECT = {
    "1024x1024": "1:1",
    "1536x1024": "3:2",
    "1024x1536": "2:3",
}
_QUALITY_TO_GEMINI_IMAGE_SIZE = {
    "low": "1K",
    "medium": "2K",
    "high": "4K",
}


def _gemini_image_config(size: str | None, quality: str | None) -> dict | None:
    """Map the generic size/quality to Gemini's native imageConfig."""
    config: dict = {}
    if size in _OPENAI_SIZE_TO_GEMINI_ASPECT:
        config["aspectRatio"] = _OPENAI_SIZE_TO_GEMINI_ASPECT[size]
    if quality in _QUALITY_TO_GEMINI_IMAGE_SIZE:
        config["imageSize"] = _QUALITY_TO_GEMINI_IMAGE_SIZE[quality]
    return config or None


class ImageResult(NamedTuple):
    """One model response: image and/or text, plus token usage."""

    output: str | None
    mime_type: str | None
    text: str | None
    input_tokens: int = 0
    output_tokens: int = 0


def _model_cost_entry(provider: str, model: str) -> dict | None:
    """Read LiteLLM's catalog entry for a provider/model pair."""
    for candidate in (model, f"{provider}/{model}" if provider and "/" not in model else None):
        if not candidate:
            continue
        entry = litellm.model_cost.get(candidate)
        if entry:
            return entry
    return None


def _is_text_vision_model(provider: str, model: str) -> bool:
    """Chat text models with vision input answer text questions but never draw images."""
    entry = _model_cost_entry(provider, model)
    if not entry:
        return False
    return entry.get("mode") == "chat" and bool(entry.get("supports_vision"))


def _is_text_model(provider: str, model: str) -> bool:
    """Chat text models (vision or not) never draw images."""
    entry = _model_cost_entry(provider, model)
    return bool(entry) and entry.get("mode") == "chat"


def _is_conversational_image_model(provider: str, model: str) -> bool:
    """Answer-style image models return text and/or an image; pure predictors only return images."""
    for candidate in (model, f"{provider}/{model}" if provider and "/" not in model else None):
        if not candidate:
            continue
        entry = litellm.model_cost.get(candidate)
        if not entry:
            continue
        endpoints = entry.get("supported_endpoints") or []
        output_modalities = (
            entry.get("supported_output_modalities") or entry.get("supported_modalities") or []
        )
        if endpoints or output_modalities:
            return "/v1/chat/completions" in endpoints and "image" in output_modalities
        return False
    lowered = model.lower()
    return (
        "nano-banana" in lowered
        or "flash-image" in lowered
        or ("gemini" in lowered and "image" in lowered)
    )


def _usage_tokens(usage: object) -> tuple[int, int]:
    """Read input/output token counts from an image or chat usage object."""
    if usage is None:
        return 0, 0

    def read(key: str) -> object:
        if isinstance(usage, dict):
            return usage.get(key)
        return getattr(usage, key, None)

    input_tokens = read("input_tokens") or read("prompt_tokens") or 0
    output_tokens = read("output_tokens") or read("completion_tokens") or 0
    return int(input_tokens or 0), int(output_tokens or 0)


def _require_https_host(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise UnsafeUrlError("Provider image URLs must be https URLs with a host.")
    return parsed.hostname


async def _read_capped_image(response: httpx.Response, subject: str = "provider image") -> bytes:
    buffer = bytearray()
    async for chunk in response.aiter_bytes():
        if len(buffer) + len(chunk) > _MAX_IMAGE_BYTES:
            raise UnsafeUrlError(
                f"The {subject} is larger than {_MAX_IMAGE_BYTES // (1024 * 1024)} MB."
            )
        buffer.extend(chunk)
    return bytes(buffer)


async def _fetch_image_bytes(url: str, *, subject: str = "provider image") -> bytes:
    """Fetch an image URL through the guarded path so it can be carried inline."""
    await resolve_public_addresses_async(_require_https_host(url))
    # IMPORTANT NOTE: the pre-check denies early, while the pinned transport re-validates every connection at connect time; together they close the resolve→connect DNS-rebinding gap, including across redirects.
    async with httpx.AsyncClient(
        timeout=_IMAGE_FETCH_TIMEOUT_SECONDS,
        verify=settings.SSL_VERIFY,
        follow_redirects=False,
        transport=PublicHostTransport(verify=settings.SSL_VERIFY),
    ) as client:
        current = url
        for _ in range(_IMAGE_FETCH_MAX_REDIRECTS + 1):
            async with client.stream("GET", current) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        response.raise_for_status()
                        raise UnsafeUrlError(f"The {subject} redirected without a location.")
                    current = urljoin(current, location)
                    await resolve_public_addresses_async(_require_https_host(current))
                    continue
                response.raise_for_status()
                return await _read_capped_image(response, subject)

    raise UnsafeUrlError(f"The {subject} URL redirected too many times.")


async def _first_image_bytes(response) -> bytes:
    """Return the first image from a LiteLLM `ImageResponse` as raw bytes.

    Providers return either inline base64 (`b64_json`) or a short-lived URL, so
    a URL result is fetched here and cached inline with the response.
    """
    images = getattr(response, "data", None) or []
    if not images:
        raise ValueError("The provider returned no image.")

    first = images[0]
    inline = getattr(first, "b64_json", None)
    if inline:
        return base64.b64decode(inline, validate=True)

    url = getattr(first, "url", None)
    if not url:
        raise ValueError("The provider returned an image without content.")

    return await _fetch_image_bytes(url)


def sniff_image_mime_type(raw: bytes) -> str | None:
    """Return the MIME type of PNG, JPEG or WebP bytes, or None for anything else."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _image_mime_type(raw: bytes) -> str:
    """Sniff the MIME type of image bytes for the inline data URL."""
    # IMPORTANT NOTE: an unrecognized format still has to produce a well-formed
    # data URL; the bytes are forwarded untouched under the generic image type.
    return sniff_image_mime_type(raw) or "image/png"


def _as_data_url(raw: bytes, mime_type: str) -> str:
    return f"data:{mime_type};base64,{base64.b64encode(raw).decode('utf-8')}"


def _message_image_url(image: object) -> str | None:
    """Read the URL from one LiteLLM chat message image entry."""
    image_url = (
        image.get("image_url") if isinstance(image, dict) else getattr(image, "image_url", None)
    )
    if isinstance(image_url, dict):
        url = image_url.get("url")
        return url if isinstance(url, str) else None
    return image_url if isinstance(image_url, str) else None


def _message_text(content: object) -> str | None:
    """Read text from a chat message, whether providers return a string or parts."""
    if isinstance(content, str):
        stripped = content.strip()
        return stripped or None
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                if item.strip():
                    parts.append(item.strip())
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    parts.append(text.strip())
            else:
                text = getattr(item, "text", None)
                if isinstance(text, str) and text.strip():
                    parts.append(text.strip())
        joined = " ".join(parts).strip()
        return joined or None
    return None


class LiteLLMService:
    """Encapsulates direct LiteLLM calls for text, embeddings, STT, TTS and images."""

    async def chat_completion(
        self,
        request: LLMGenerationRequest,
        *,
        messages: list[dict],
        response_format: dict | None,
        user: User,
    ):
        litellm_model = build_litellm_model(request.provider, request.model)
        # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it
        # off the event loop so audio and turn handling keep running.
        credential_resolution = await asyncio.to_thread(
            resolve_credentials,
            request.provider,
            request.credential_name,
            user,
            model=request.model,
            capability="text",
        )
        # Carry the resolved vault credential name for BYOK usage attribution.
        request.credential_name = credential_resolution.credential_name
        kwargs: dict = dict(credential_resolution.kwargs)

        kwargs.update(
            {
                "model": litellm_model,
                "messages": messages,
                "stream": request.stream,
                "drop_params": True,
            }
        )
        if request.stream:
            kwargs["stream_options"] = {"include_usage": True}
        if request.max_output_tokens:
            kwargs["max_tokens"] = request.max_output_tokens
        if request.stop is not None:
            kwargs["stop"] = request.stop
        if request.seed is not None:
            kwargs["seed"] = request.seed
        if request.reasoning_effort:
            kwargs["reasoning_effort"] = request.reasoning_effort
        if response_format is not None:
            # Some providers require response_format to be JSON-serializable dict.
            kwargs["response_format"] = response_format

        logger.debug(
            f"[LLM-V2] chat_completion provider={request.provider} "
            f"model={request.model} stream={request.stream}"
        )
        try:
            return await litellm.acompletion(**kwargs)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(
                logger, e,
                f"[LLM-V2] chat_completion error for {request.provider}/{request.model}: ",
            )
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Provider '{request.provider}' failed to complete the request "
                    f"for model '{request.model}'. {redact_secrets(friendly_error(e))}"
                ),
            )

    async def embed(
        self,
        request: EmbeddingRequest,
        *,
        input_texts: list[str],
        user: User,
    ):
        litellm_model = build_litellm_model(request.provider, request.model)
        # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it
        # off the event loop so audio and turn handling keep running.
        credential_resolution = await asyncio.to_thread(
            resolve_credentials,
            request.provider,
            request.credential_name,
            user,
            model=request.model,
            capability="embedding",
        )
        # Carry the resolved vault credential name for BYOK usage attribution.
        request.credential_name = credential_resolution.credential_name
        kwargs: dict = dict(credential_resolution.kwargs)

        kwargs.update(
            {
                "model": litellm_model,
                "input": input_texts,
                "encoding_format": request.encoding_format,
            }
        )
        if request.dimensions:
            kwargs["dimensions"] = request.dimensions

        logger.debug(
            f"[LLM-V2] embed provider={request.provider} model={request.model} "
            f"inputs={len(input_texts)}"
        )
        try:
            return await litellm.aembedding(**kwargs)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(
                logger, e,
                f"[LLM-V2] embed error for {request.provider}/{request.model}: ",
            )
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Provider '{request.provider}' failed to compute embeddings "
                    f"for model '{request.model}'. {friendly_error(e)}"
                ),
            )

    async def transcribe(
        self,
        provider: str,
        model: str,
        *,
        file: bytes,
        filename: str,
        content_type: str,
        language: str | None = None,
        credential_name: str | None = None,
        user: User,
    ):
        """Audio-to-text (non-streaming): OpenAI and ElevenLabs use their SDK; `litellm.atranscription` otherwise.

        The audio is passed as a (filename, bytes, content type) tuple because
        LiteLLM labels raw bytes as WAV; `language` is forwarded when provided.
        """
        litellm_model = build_litellm_model(provider, model)
        # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it
        # off the event loop so audio and turn handling keep running.
        credential_resolution = await asyncio.to_thread(
            resolve_credentials,
            provider,
            credential_name,
            user,
            model=model,
            capability="stt",
        )
        kwargs: dict = dict(credential_resolution.kwargs)
        kwargs.update(
            {
                "model": litellm_model,
                "file": (filename, file, content_type),
            }
        )
        if language:
            kwargs["language"] = language

        logger.debug(
            f"[LLM-V2] transcribe provider={provider} model={model}"
        )
        try:
            if provider == "openai":
                return await openai_media.transcribe(
                    credential_resolution.kwargs, model, (filename, file, content_type), language
                )
            if provider == "elevenlabs":
                return await elevenlabs_sdk.transcribe(
                    credential_resolution.kwargs,
                    strip_catalog_prefix(model, provider),
                    (filename, file, content_type),
                    language,
                )
            return await litellm.atranscription(**kwargs)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(
                logger, e,
                f"[LLM-V2] transcribe error for {provider}/{model}: ",
            )
            if not is_byok(credential_name) and getattr(e, "status_code", None) in _PLATFORM_KEY_REJECTED_STATUSES:
                raise HTTPException(status_code=503, detail="The platform speech model is unavailable.")
            raise HTTPException(
                status_code=502,
                detail=f"The speech provider rejected the recording: {short_provider_reason(e)}",
            )

    async def synthesize(
        self,
        provider: str,
        model: str,
        *,
        input: str,
        voice: str,
        speed: float = 1.0,
        credential_name: str | None = None,
        user: User,
    ):
        """Text-to-speech (non-streaming): OpenAI and ElevenLabs use their SDK; `litellm.aspeech` otherwise.

        Returns the raw audio bytes; the caller is responsible for encoding
        them (e.g. base64) into the capability response DTO.
        """
        litellm_model = build_litellm_model(provider, model)
        # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it
        # off the event loop so audio and turn handling keep running.
        credential_resolution = await asyncio.to_thread(
            resolve_credentials,
            provider,
            credential_name,
            user,
            model=model,
            capability="tts",
        )
        kwargs: dict = dict(credential_resolution.kwargs)
        
        kwargs.update(
            {
                "model": litellm_model,
                "input": input,
                "voice": voice,
                "speed": speed,
            }
        )

        logger.debug(
            f"[LLM-V2] synthesize provider={provider} model={model}"
        )
        try:
            if provider == "openai":
                return await openai_media.synthesize(credential_resolution.kwargs, model, input, voice, speed)
            if provider == "elevenlabs":
                return await elevenlabs_sdk.synthesize(
                    credential_resolution.kwargs,
                    strip_catalog_prefix(model, provider),
                    input,
                    elevenlabs_sdk.voice_id_for_alias(voice),
                    speed,
                )
            resp = await litellm.aspeech(**kwargs)
            return resp.content if hasattr(resp, "content") else bytes(resp)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(
                logger, e,
                f"[LLM-V2] synthesize error for {provider}/{model}: ",
            )
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Provider '{provider}' failed to synthesize speech "
                    f"for model '{model}'. {friendly_error(e)}"
                ),
            )

    async def generate_image(
        self,
        provider: str,
        model: str,
        *,
        prompt: str,
        reference_images: list[bytes] | None = None,
        size: str | None = None,
        quality: str | None = None,
        operation: str = "generate",
        credential_name: str | None = None,
        user: User,
    ) -> ImageResult:
        """Run one image operation through LiteLLM and return its image, text and tokens.

        ``operation`` decides the job: ``generate`` creates or edits an image
        (using references when present) and ``analyse`` asks a vision model for
        text. The prompt never flips the operation. Generate on a text-only
        model, Analyse on a pure image model, and Analyse on a text model
        without vision fail with a readable 400 before the provider call.
        Answer-style image models go through chat completions with both
        modalities requested; Analyse returns their text and Generate requires
        an image. Other image models call `litellm.aimage_generation` (no
        references) or `litellm.aimage_edit` (references); the first returned
        image wins and is normalized to a `data:<mime>;base64,` URL, as TTS
        audio is. Size and quality pass through where the model supports them
        and are dropped otherwise, so the model default applies; Analyse
        ignores both.
        """
        operation = (operation or "generate").strip().lower()
        if operation not in ("generate", "analyse"):
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported image operation '{operation}'. Use generate or analyse.",
            )
        # IMPORTANT NOTE: OpenAI draws images through its image endpoints, never a chat turn.
        conversational = provider != "openai" and _is_conversational_image_model(provider, model)
        text_vision = _is_text_vision_model(provider, model)
        if text_vision:
            image_capability = "text"
        elif operation == "generate" and reference_images and not conversational:
            image_capability = "image_edit"
        else:
            image_capability = "image_generation"
        litellm_model = build_litellm_model(provider, model)
        credential_resolution = resolve_credentials(
            provider,
            credential_name,
            user,
            model=model,
            capability=image_capability,
        )
        kwargs: dict = dict(credential_resolution.kwargs)
        kwargs.update(
            {
                "model": litellm_model,
                "prompt": prompt,
                "n": 1,
                "timeout": _IMAGE_REQUEST_TIMEOUT_SECONDS,
                # IMPORTANT NOTE: size/quality support varies by model; dropping
                # unsupported params keeps one provider-neutral call path.
                "drop_params": True,
            }
        )
        effective_size = size if size in _IMAGE_CONCRETE_SIZES else None
        effective_quality = quality if quality in _IMAGE_CONCRETE_QUALITIES else None
        if effective_size:
            kwargs["size"] = effective_size
        if effective_quality:
            kwargs["quality"] = effective_quality
        if reference_images:
            kwargs["image"] = (
                reference_images if len(reference_images) > 1 else reference_images[0]
            )

        logger.debug(
            f"[LLM-V2] generate_image operation={operation} provider={provider} "
            f"model={model} references={len(reference_images or [])}"
        )
        try:
            if operation == "analyse":
                if text_vision:
                    return await self._text_answer(
                        provider=provider,
                        model=model,
                        litellm_model=litellm_model,
                        prompt=prompt,
                        reference_images=reference_images,
                        credential_kwargs=dict(credential_resolution.kwargs),
                    )
                if conversational:
                    result = await self._conversational_image(
                        litellm_model=litellm_model,
                        prompt=prompt,
                        reference_images=reference_images,
                        size=None,
                        quality=None,
                        credential_kwargs=dict(credential_resolution.kwargs),
                    )
                    if not result.text:
                        raise HTTPException(
                            status_code=400, detail=IMAGE_ANALYSE_EMPTY_MESSAGE
                        )
                    return ImageResult(
                        None, None, result.text, result.input_tokens, result.output_tokens
                    )
                if _is_text_model(provider, model):
                    raise HTTPException(
                        status_code=400, detail=IMAGE_TEXT_NO_VISION_MESSAGE
                    )
                raise HTTPException(status_code=400, detail=IMAGE_TEXT_TASK_MESSAGE)

            if text_vision:
                raise HTTPException(
                    status_code=400, detail=IMAGE_GENERATE_TEXT_MODEL_MESSAGE
                )
            if conversational:
                result = await self._conversational_image(
                    litellm_model=litellm_model,
                    prompt=prompt,
                    reference_images=reference_images,
                    size=effective_size,
                    quality=effective_quality,
                    credential_kwargs=dict(credential_resolution.kwargs),
                )
                if not result.output:
                    raise HTTPException(
                        status_code=400, detail=IMAGE_GENERATE_EMPTY_MESSAGE
                    )
                return result
            if provider == "openai":
                response = await openai_media.image(
                    credential_resolution.kwargs,
                    model,
                    prompt,
                    effective_size,
                    effective_quality,
                    [(_image_mime_type(raw), raw) for raw in reference_images or []],
                )
            elif reference_images:
                # IMPORTANT NOTE: LiteLLM's image edit call forwards `drop_params`
                # to the provider as a form field, which OpenAI rejects. Retry
                # without size/quality when the edit model does not support them.
                edit_kwargs = {key: value for key, value in kwargs.items() if key != "drop_params"}
                try:
                    response = await litellm.aimage_edit(**edit_kwargs)
                except litellm.UnsupportedParamsError:
                    if "size" not in edit_kwargs and "quality" not in edit_kwargs:
                        raise
                    edit_kwargs.pop("size", None)
                    edit_kwargs.pop("quality", None)
                    response = await litellm.aimage_edit(**edit_kwargs)
            else:
                response = await litellm.aimage_generation(**kwargs)
            raw = await _first_image_bytes(response)
            mime_type = _image_mime_type(raw)
            input_tokens, output_tokens = _usage_tokens(getattr(response, "usage", None))
            return ImageResult(
                _as_data_url(raw, mime_type), mime_type, None, input_tokens, output_tokens
            )
        except HTTPException:
            raise
        except Exception as e:
            log_exception(
                logger, e,
                f"[LLM-V2] generate_image error for {provider}/{model}: ",
            )
            task = "analyse images" if operation == "analyse" else "generate an image"
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Provider '{provider}' failed to {task} "
                    f"for model '{model}'. {friendly_error(e)}"
                ),
            )

    async def _conversational_image(
        self,
        *,
        litellm_model: str,
        prompt: str,
        reference_images: list[bytes] | None,
        size: str | None = None,
        quality: str | None = None,
        credential_kwargs: dict,
    ) -> ImageResult:
        """Ask an answer-style image model for text and/or an image in one chat turn.

        Both modalities are always requested so the model may return text-only,
        image-only, or both; the caller then checks the result against the
        selected operation. Size and quality travel in
        every provider schema at once (OpenAI `size`/`quality` plus Gemini
        `aspectRatio`/`imageSize`/`imageConfig`) so each provider uses what it
        supports and `drop_params` drops the rest.
        """
        content: list[dict] = [{"type": "text", "text": prompt}]
        for raw in reference_images or []:
            mime_type = _image_mime_type(raw)
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": _as_data_url(raw, mime_type)},
                }
            )

        kwargs: dict = dict(credential_kwargs)
        kwargs.update(
            {
                "model": litellm_model,
                "messages": [{"role": "user", "content": content}],
                "modalities": ["image", "text"],
                "drop_params": True,
                "timeout": _IMAGE_REQUEST_TIMEOUT_SECONDS,
            }
        )
        if size in _IMAGE_CONCRETE_SIZES:
            kwargs["size"] = size
        if quality in _IMAGE_CONCRETE_QUALITIES:
            kwargs["quality"] = quality
        image_config = _gemini_image_config(size, quality)
        if image_config is not None:
            kwargs["imageConfig"] = image_config
            if "aspectRatio" in image_config:
                kwargs["aspectRatio"] = image_config["aspectRatio"]
            if "imageSize" in image_config:
                kwargs["imageSize"] = image_config["imageSize"]
        response = await litellm.acompletion(**kwargs)
        input_tokens, output_tokens = _usage_tokens(getattr(response, "usage", None))
        message = response.choices[0].message
        text = _message_text(message.content)

        images = getattr(message, "images", None) or []
        image_url = _message_image_url(images[0]) if images else None
        if not image_url:
            if text:
                return ImageResult(None, None, text, input_tokens, output_tokens)
            raise ValueError("The provider returned no image or text.")

        if image_url.startswith("data:"):
            _, _, payload = image_url.partition(",")
            payload = payload.strip()
            if not payload:
                if text:
                    return ImageResult(None, None, text, input_tokens, output_tokens)
                raise ValueError("The provider returned no image or text.")
            mime_type = _image_mime_type(base64.b64decode(payload))
            return ImageResult(
                f"data:{mime_type};base64,{payload}",
                mime_type,
                text,
                input_tokens,
                output_tokens,
            )

        raw = await _fetch_image_bytes(image_url)
        mime_type = _image_mime_type(raw)
        return ImageResult(
            _as_data_url(raw, mime_type), mime_type, text, input_tokens, output_tokens
        )

    async def _text_answer(
        self,
        *,
        provider: str,
        model: str,
        litellm_model: str,
        prompt: str,
        reference_images: list[bytes] | None,
        credential_kwargs: dict,
    ) -> ImageResult:
        """Ask a vision chat model for text only; it never draws images."""
        content: list[dict] = [{"type": "text", "text": prompt}]
        for raw in reference_images or []:
            mime_type = _image_mime_type(raw)
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": _as_data_url(raw, mime_type)},
                }
            )

        if provider == "openai":
            text, input_tokens, output_tokens = await openai_media.text_answer(credential_kwargs, model, content)
            text = _message_text(text)
        else:
            kwargs: dict = dict(credential_kwargs)
            kwargs.update(
                {
                    "model": litellm_model,
                    "messages": [{"role": "user", "content": content}],
                    "drop_params": True,
                    "timeout": _IMAGE_REQUEST_TIMEOUT_SECONDS,
                }
            )
            response = await litellm.acompletion(**kwargs)
            input_tokens, output_tokens = _usage_tokens(getattr(response, "usage", None))
            text = _message_text(response.choices[0].message.content)
        if not text:
            raise ValueError("The provider returned no text.")
        return ImageResult(None, None, text, input_tokens, output_tokens)

    async def list_providers(
        self,
        capability: str | None = None,
        provider: str | None = None,
    ) -> list[ProviderInfo]:
        """Return providers supported by LiteLLM (dynamic), each with its capabilities.

        Capabilities are derived from each provider's models in LiteLLM's model
        catalog via `capability_for_model`.

        Optional filters:
            capability: keep only providers that support this capability.
            provider: keep only providers whose name matches (case-insensitive).
        """
        try:
            providers = [p.value for p in litellm.LlmProviders]
            # De-duplicate while preserving order.
            seen: set[str] = set()
            unique: list[str] = []
            for p in providers:
                if p not in seen:
                    seen.add(p)
                    unique.append(p)
            unique.sort()

            result: list[ProviderInfo] = []
            for name in unique:
                # Filter by explicit provider name.
                if provider and name.lower() != provider.strip().lower():
                    continue

                models = litellm.models_by_provider.get(name, set())
                models = {m for m in models if isinstance(m, str)}
                capabilities: set[str] = set()
                for m in models:
                    cap = capability_for_model(m)
                    if cap:
                        capabilities.add(cap)
                if capability and capability not in capabilities:
                    continue
                result.append(
                    ProviderInfo(
                        name=name,
                        capabilities=sorted(capabilities),
                    )
                )
            return result
        except Exception as e:
            log_exception(logger, e, "[LLM-V2] list_providers error: ")
            raise HTTPException(status_code=500, detail="Error listing providers.")

    async def list_models(
        self,
        provider: str,
        capability: str | None = None,
        *,
        credential_name: str | None = None,
        user: User | None = None,
    ) -> list[ModelInfo]:
        """Return per-model metadata for a provider via LiteLLM (dynamic).

        When `capability` is provided, only models whose capability matches are
        returned. Provider aliases (e.g. 'google' -> 'gemini') are normalized.

        Live-source providers do not use LiteLLM's catalog. For Ollama (on-prem and
        cloud), when a `credential_name` is supplied the list is discovered from the
        Ollama server via `GET {base_url}/api/tags`. For OpenRouter the list comes
        from OpenRouter's model API, with the credential's key when one is supplied.
        `user` is required in both cases to resolve the credential from the vault.
        """
        try:
            provider = normalize_provider(provider)

            if provider in OLLAMA_PROVIDERS and credential_name:
                if user is None:
                    raise HTTPException(
                        status_code=400,
                        detail="An authenticated user is required to resolve the Ollama credential.",
                    )
                return await discover_ollama_models(provider, credential_name, user)

            if provider == OPENROUTER_PROVIDER:
                if user is None:
                    raise HTTPException(
                        status_code=400,
                        detail="An authenticated user is required to resolve the OpenRouter credential.",
                    )
                return await discover_openrouter_models(credential_name, user, capability)

            models = litellm.models_by_provider.get(provider, set())
            models = {m for m in models if isinstance(m, str)}
            if capability is not None:
                models = {m for m in models if capability_for_model(m) == capability}
            return [
                ModelInfo(**model_metadata(provider, m, capability))
                for m in sorted(models)
            ]
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, f"[LLM-V2] list_models error for {provider}: ")
            raise HTTPException(status_code=500, detail="Error listing models.")

    async def get_models(
        self,
        provider: str,
        capability: str | None = None,
        *,
        credential_name: str | None = None,
        user: User | None = None,
    ) -> list[ModelInfo]:
        """Public capability-aware model listing for a provider.

        Mirrors the requested interface `get_models(provider='openai',
        capability='embedding')`. Delegates to `list_models`.
        """
        return await self.list_models(
            provider,
            capability,
            credential_name=credential_name,
            user=user,
        )


litellm_service = LiteLLMService()
