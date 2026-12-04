# Thin wrapper around LiteLLM for the LiteLLM feature.
#
# Responsibilities:
#   - Build the LiteLLM model string via the registry.
#   - Call `litellm.acompletion` / `litellm.aembedding` /
#     `litellm.atranscription` / `litellm.aspeech`.
#   - Normalize LiteLLM/provider exceptions into HTTPException.
#
# Credential resolution (env vs BYOK) lives in `core/credentials.py` and is
# shared by every capability folder.
from __future__ import annotations

import base64
from urllib.parse import urljoin, urlparse

import httpx
import litellm
from fastapi import HTTPException

from app.core.config import settings
from app.core.logger import log_exception, logger
from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_executor import PublicHostTransport
from app.features.custom_tools.url_guard import UnsafeUrlError, resolve_public_addresses_async
from app.utils.errors import friendly_error

from .credentials import resolve_credentials
from .ollama_discovery import OLLAMA_PROVIDERS, discover_ollama_models
from .provider_registry import (
    build_litellm_model,
    capability_for_model,
    model_metadata,
    normalize_provider,
)
from .schemas import EmbeddingRequest, LLMGenerationRequest, ModelInfo, ProviderInfo

def _should_send_top_p(request: LLMGenerationRequest) -> bool:
    if request.top_p is None or request.top_p >= 1.0:
        return False
    # IMPORTANT NOTE: Claude 4.5+ models reject requests that set both temperature and top_p.
    is_claude = "claude" in request.model.lower() or normalize_provider(request.provider) == "anthropic"
    return not (is_claude and request.temperature is not None)


_IMAGE_FETCH_TIMEOUT_SECONDS = 60.0
_IMAGE_FETCH_MAX_REDIRECTS = 3
_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_VIDEO_FETCH_TIMEOUT_SECONDS = 300.0
_VIDEO_FETCH_MAX_REDIRECTS = 3
_MAX_VIDEO_BYTES = 110 * 1024 * 1024
_IMAGE_REQUEST_TIMEOUT_SECONDS = 300.0
_IMAGE_CONCRETE_SIZES = ("1024x1024", "1536x1024", "1024x1536")
_IMAGE_CONCRETE_QUALITIES = ("low", "medium", "high")


def _is_conversational_image_model(model: str) -> bool:
    """Answer-style image models return text and/or an image; pure predictors only return images."""
    lowered = model.lower()
    return (
        "nano-banana" in lowered
        or "flash-image" in lowered
        or ("gemini" in lowered and "image" in lowered)
    )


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


async def _read_capped_video(response: httpx.Response, subject: str = "provider video") -> bytes:
    buffer = bytearray()
    async for chunk in response.aiter_bytes():
        if len(buffer) + len(chunk) > _MAX_VIDEO_BYTES:
            raise UnsafeUrlError(
                f"The {subject} is larger than {_MAX_VIDEO_BYTES // (1024 * 1024)} MB."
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


async def _fetch_video_bytes(url: str, *, subject: str = "provider video") -> bytes:
    """Fetch a provider video URL through the guarded path with the 100 MB clip cap."""
    await resolve_public_addresses_async(_require_https_host(url))
    # IMPORTANT NOTE: the pre-check denies early, while the pinned transport re-validates every connection at connect time; together they close the resolve→connect DNS-rebinding gap, including across redirects.
    async with httpx.AsyncClient(
        timeout=_VIDEO_FETCH_TIMEOUT_SECONDS,
        verify=settings.SSL_VERIFY,
        follow_redirects=False,
        transport=PublicHostTransport(verify=settings.SSL_VERIFY),
    ) as client:
        current = url
        for _ in range(_VIDEO_FETCH_MAX_REDIRECTS + 1):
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
                return await _read_capped_video(response, subject)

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
        credential_resolution = resolve_credentials(
            request.provider,
            request.credential_name,
            user,
        )
        # Carry the resolved vault credential name for BYOK usage attribution.
        request.credential_name = credential_resolution.credential_name
        kwargs: dict = dict(credential_resolution.kwargs)

        kwargs.update(
            {
                "model": litellm_model,
                "messages": messages,
                "temperature": 1.0 if request.temperature is None else request.temperature,
                "stream": request.stream,
                # OpenAI gpt-5-* models reject top_p; let LiteLLM drop params
                # that the provider/model does not support instead of failing.
                "drop_params": True,
            }
        )
        if _should_send_top_p(request):
            kwargs["top_p"] = request.top_p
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
                    f"for model '{request.model}'. {friendly_error(e)}"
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
        credential_resolution = resolve_credentials(
            request.provider,
            request.credential_name,
            user,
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
        language: str | None = None,
        credential_name: str | None = None,
        user: User,
    ):
        """Audio-to-text via `litellm.atranscription` (non-streaming).

        The audio file is passed as raw bytes with a filename so LiteLLM can
        classify the upload; `language` is forwarded when provided.
        """
        litellm_model = build_litellm_model(provider, model)
        credential_resolution = resolve_credentials(
            provider,
            credential_name,
            user,
        )
        kwargs: dict = dict(credential_resolution.kwargs)
        kwargs.update(
            {
                "model": litellm_model,
                "file": file,
                "filename": filename,
            }
        )
        if language:
            kwargs["language"] = language

        logger.debug(
            f"[LLM-V2] transcribe provider={provider} model={model}"
        )
        try:
            return await litellm.atranscription(**kwargs)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(
                logger, e,
                f"[LLM-V2] transcribe error for {provider}/{model}: ",
            )
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Provider '{provider}' failed to transcribe audio "
                    f"for model '{model}'. {friendly_error(e)}"
                ),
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
        """Text-to-speech via `litellm.aspeech` (non-streaming).

        Returns the raw audio bytes; the caller is responsible for encoding
        them (e.g. base64) into the capability response DTO.
        """
        litellm_model = build_litellm_model(provider, model)
        credential_resolution = resolve_credentials(
            provider,
            credential_name,
            user,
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
        credential_name: str | None = None,
        user: User,
    ) -> tuple[str | None, str | None, str | None]:
        """Run one image prompt through LiteLLM and return `(data_url, mime, text)`.

        Answer-style image models go through chat completions so a question
        prompt returns its text answer alongside any image. Other image models
        call `litellm.aimage_generation` (no references) or `litellm.aimage_edit`
        (references); the first returned image wins and is normalized to a
        `data:<mime>;base64,` URL, as TTS audio is. Size and quality pass
        through where the model supports them and are dropped otherwise, so the
        model default applies.
        """
        litellm_model = build_litellm_model(provider, model)
        credential_resolution = resolve_credentials(
            provider,
            credential_name,
            user,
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
            f"[LLM-V2] generate_image provider={provider} model={model} "
            f"references={len(reference_images or [])}"
        )
        try:
            if _is_conversational_image_model(model):
                return await self._conversational_image(
                    litellm_model=litellm_model,
                    prompt=prompt,
                    reference_images=reference_images,
                    credential_kwargs=dict(credential_resolution.kwargs),
                )
            if reference_images:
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
            return _as_data_url(raw, mime_type), mime_type, None
        except HTTPException:
            raise
        except Exception as e:
            log_exception(
                logger, e,
                f"[LLM-V2] generate_image error for {provider}/{model}: ",
            )
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Provider '{provider}' failed to generate an image "
                    f"for model '{model}'. {friendly_error(e)}"
                ),
            )

    async def _conversational_image(
        self,
        *,
        litellm_model: str,
        prompt: str,
        reference_images: list[bytes] | None,
        credential_kwargs: dict,
    ) -> tuple[str | None, str | None, str | None]:
        """Ask an answer-style image model for text and/or an image in one chat turn."""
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
        response = await litellm.acompletion(**kwargs)
        message = response.choices[0].message
        text = message.content.strip() if isinstance(message.content, str) else None

        images = getattr(message, "images", None) or []
        image_url = _message_image_url(images[0]) if images else None
        if not image_url:
            if text:
                return None, None, text
            raise ValueError("The provider returned no image or text.")

        if image_url.startswith("data:"):
            _, _, payload = image_url.partition(",")
            mime_type = _image_mime_type(base64.b64decode(payload))
            return f"data:{mime_type};base64,{payload}", mime_type, text

        raw = await _fetch_image_bytes(image_url)
        mime_type = _image_mime_type(raw)
        return _as_data_url(raw, mime_type), mime_type, text

    async def generate_video(
        self,
        provider: str,
        model: str,
        *,
        prompt: str,
        start_image_bytes: bytes | None = None,
        duration: str | int | None = None,
        shape: str | None = None,
        quality: str | None = None,
        credential_name: str | None = None,
        user: User,
    ) -> str:
        """Start one video generation job and return the provider job id."""
        from io import BytesIO

        from ..videos.options import resolve_size

        litellm_model = build_litellm_model(provider, model)
        credential_resolution = resolve_credentials(provider, credential_name, user)
        kwargs: dict = dict(credential_resolution.kwargs)
        size = resolve_size(shape, quality)
        seconds = None
        try:
            seconds = int(str(duration).strip()) if duration is not None and str(duration).strip() else None
        except ValueError:
            seconds = None
        kwargs.update({"model": litellm_model, "prompt": prompt, "timeout": 600})
        if seconds:
            kwargs["seconds"] = str(seconds)
        if size:
            kwargs["size"] = size
        if start_image_bytes:
            named = BytesIO(start_image_bytes)
            named.name = "start-image.png"
            kwargs["input_reference"] = named
        try:
            response = await litellm.avideo_generation(**kwargs)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, f"[LLM-V2] generate_video error for {provider}/{model}: ")
            raise HTTPException(status_code=502, detail=f"Provider '{provider}' failed to start video generation for model '{model}'. {friendly_error(e)}")
        job_id = getattr(response, "id", None) or getattr(response, "job_id", None) or ""
        if not job_id and isinstance(response, dict):
            job_id = response.get("id") or response.get("job_id") or ""
        return str(job_id)

    async def get_video_status(self, provider: str, model: str, provider_job_id: str, user: User, *, credential_name: str | None = None) -> tuple[str, float | None]:
        """Read the provider video job stage and optional percentage."""
        litellm_model = build_litellm_model(provider, model)
        credential_resolution = resolve_credentials(provider, credential_name, user)
        kwargs: dict = dict(credential_resolution.kwargs)
        kwargs.update({"model": litellm_model, "job_id": provider_job_id})
        try:
            response = await litellm.avideo_status(**kwargs)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, f"[LLM-V2] video status error for {provider}/{model}: ")
            raise HTTPException(status_code=502, detail=f"Provider '{provider}' failed to read video status for model '{model}'. {friendly_error(e)}")
        status = getattr(response, "status", None) or (response.get("status") if isinstance(response, dict) else None) or "generating"
        progress = getattr(response, "progress", None) or (response.get("progress") if isinstance(response, dict) else None)
        mapping = {"queued": "queued", "in_progress": "generating", "generating": "generating", "completed": "completed", "succeeded": "completed", "failed": "failed", "cancelled": "cancelled"}
        return mapping.get(str(status).lower(), "generating"), progress

    async def download_video(self, provider: str, model: str, provider_job_id: str, user: User, *, credential_name: str | None = None) -> bytes:
        """Download the finished provider clip as MP4 bytes."""
        litellm_model = build_litellm_model(provider, model)
        credential_resolution = resolve_credentials(provider, credential_name, user)
        kwargs: dict = dict(credential_resolution.kwargs)
        kwargs.update({"model": litellm_model, "job_id": provider_job_id})
        try:
            response = await litellm.avideo_content(**kwargs)
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, f"[LLM-V2] video download error for {provider}/{model}: ")
            raise HTTPException(status_code=502, detail=f"Provider '{provider}' failed to download video for model '{model}'. {friendly_error(e)}")
        content = getattr(response, "content", None) or getattr(response, "video", None) or response
        if isinstance(content, bytes):
            return content
        if isinstance(content, str):
            import base64 as _b64

            if content.startswith("data:"):
                return _b64.b64decode(content.split(",", 1)[1])
            if content.startswith("https://"):
                # IMPORTANT NOTE: providers commonly return a URL; fetch it
                # through the guarded video path (100 MB clip cap).
                return await _fetch_video_bytes(content, subject="provider video")
            return content.encode("utf-8")
        return bytes(content)  # type: ignore[arg-type]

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

        For on-prem Ollama (`ollama` / `ollama_chat`), when a `credential_name` is
        supplied the model list is discovered live from the Ollama server via
        `GET {base_url}/api/tags` instead of LiteLLM's static catalog. `user` is
        required in that case to resolve the credential from the vault.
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
