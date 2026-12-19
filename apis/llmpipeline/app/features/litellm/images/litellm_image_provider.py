# LiteLLM-backed image provider.
#
# One capability covers generate, edit and analyse: reference images are
# optional context and the selected operation decides whether the model draws
# or answers in words. Image models run on the caller's own (BYOK) workspace
# credentials only, because the platform has no image models of its own and no
# credit mapping for them; usable usage is recorded against the caller's key and
# platform credits never apply.
from __future__ import annotations

import base64
import time

import httpx
from fastapi import HTTPException

from app.core.logger import log_exception, logger
from app.features.auth.authenticated_user import User
from app.features.custom_tools.url_guard import UnsafeUrlError
from app.utils.errors import friendly_error

from ..core.credit_utils import build_byok_entry, post_byok_usage, should_record_byok
from ..core.credentials import is_byok, resolve_credential_name
from ..core.litellm_service import (
    _fetch_image_bytes,
    _is_conversational_image_model,
    _is_text_vision_model,
    litellm_service,
    sniff_image_mime_type,
)
from ..core.provider_registry import (
    get_credit_service_type,
    normalize_provider,
    validate_model,
    validate_provider,
)
from ..core.schemas import (
    IMAGE_ALLOWED_QUALITIES,
    IMAGE_ALLOWED_SIZES,
    IMAGE_EMPTY_PROMPT_MESSAGE,
    IMAGE_REFERENCE_CONTENT_MESSAGE,
    IMAGE_REFERENCE_LIMIT_MESSAGE,
    IMAGE_REFERENCE_MAX_COUNT,
    IMAGE_REFERENCE_MAX_TOTAL_BYTES,
    IMAGE_REFERENCE_MIME_TYPES,
    IMAGE_REFERENCE_URL_MESSAGE,
    ImageRequest,
    ImageResponse,
)


def decode_reference_image(data_url: str) -> bytes:
    """Decode a `data:<mime>;base64,` reference image into raw bytes.

    Only the common web image types are accepted; any other type is a readable
    400 so the Test tab and flow runs can show the reason.
    """

    header, _, payload = data_url.partition(",")
    lowered = header.lower()
    if not lowered.startswith("data:") or not payload:
        raise HTTPException(
            status_code=400,
            detail="Reference images must be data URLs produced from the image file.",
        )

    mime = lowered[5:].split(";")[0].strip()
    if ";base64" not in lowered:
        raise HTTPException(
            status_code=400,
            detail="Reference images must be base64-encoded data URLs.",
        )
    if mime not in IMAGE_REFERENCE_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported reference image type '{mime or 'unknown'}'. "
                "Use a PNG, JPEG or WebP image."
            ),
        )

    try:
        return base64.b64decode(payload, validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Reference image is not valid base64.")


async def load_reference_image(reference: str) -> bytes:
    """Load an inline data URL or fetch an https:// reference, returning raw bytes.

    Anything else is refused with a readable 400 so the Test tab and flow runs
    can show the reason; fetched content must sniff as PNG, JPEG or WebP.
    """
    trimmed = reference.strip()
    if trimmed.lower().startswith("data:"):
        return decode_reference_image(trimmed)
    if not trimmed.lower().startswith("https://"):
        raise HTTPException(status_code=400, detail=IMAGE_REFERENCE_URL_MESSAGE)

    try:
        raw = await _fetch_image_bytes(trimmed, subject="reference image")
    except UnsafeUrlError as error:
        raise HTTPException(
            status_code=400,
            detail=f"The reference image URL could not be used. {error}",
        )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=400,
            detail="The reference image URL could not be downloaded.",
        )

    if sniff_image_mime_type(raw) is None:
        raise HTTPException(status_code=400, detail=IMAGE_REFERENCE_CONTENT_MESSAGE)
    return raw


def _effective_size(size: str | None) -> str | None:
    normalized = (size or "").strip().lower()
    if not normalized or normalized == "auto":
        return None
    if normalized not in IMAGE_ALLOWED_SIZES:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported image size '{size}'. "
                "Supported sizes are 1024x1024, 1536x1024, 1024x1536 and auto."
            ),
        )
    return normalized


def _effective_quality(quality: str | None) -> str | None:
    normalized = (quality or "").strip().lower()
    if not normalized:
        return None
    if normalized not in IMAGE_ALLOWED_QUALITIES:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported image quality '{quality}'. "
                "Supported qualities are low, medium, high and model default."
            ),
        )
    return normalized


class LiteLLMImageProvider:
    """Image provider that delegates to LiteLLM's image generation/edit calls."""

    async def generate(self, image_request: ImageRequest, user: User) -> ImageResponse:
        """Run one image prompt, using reference images as optional context.

        A workspace credential is required: image models are always called with
        the caller's own key, so no platform credits are checked or posted.
        """
        start_time = time.perf_counter()

        # IMPORTANT NOTE: Studio voice settings store the provider as
        # "googlegemini"; LiteLLM only accepts "gemini".
        image_request.provider = normalize_provider(image_request.provider)
        if not (image_request.prompt or "").strip():
            raise HTTPException(status_code=400, detail=IMAGE_EMPTY_PROMPT_MESSAGE)
        if not is_byok(image_request.credential_name):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Image generation needs workspace credentials. "
                    "Attach a provider credential and try again."
                ),
            )
        validate_provider(image_request.provider, image_request.credential_name)
        validate_model(image_request.provider, image_request.model, image_request.credential_name)

        if len(image_request.reference_images) > IMAGE_REFERENCE_MAX_COUNT:
            raise HTTPException(status_code=400, detail=IMAGE_REFERENCE_LIMIT_MESSAGE)
        effective_size = _effective_size(image_request.size)
        effective_quality = _effective_quality(image_request.quality)

        reference_images: list[bytes] = []
        total_reference_bytes = 0
        for reference in image_request.reference_images:
            raw = await load_reference_image(reference)
            total_reference_bytes += len(raw)
            if total_reference_bytes > IMAGE_REFERENCE_MAX_TOTAL_BYTES:
                raise HTTPException(status_code=400, detail=IMAGE_REFERENCE_LIMIT_MESSAGE)
            reference_images.append(raw)

        try:
            result = await litellm_service.generate_image(
                image_request.provider,
                image_request.model,
                prompt=image_request.prompt.strip(),
                operation=image_request.operation,
                reference_images=reference_images,
                size=effective_size,
                quality=effective_quality,
                credential_name=image_request.credential_name,
                user=user,
            )
        except HTTPException:
            # Pass through provider-requested errors (e.g. 400 validation).
            raise
        except Exception as exc:
            # Normalize unexpected provider failures into a friendly 502.
            log_exception(logger, exc, "[LLM-Image] generation error")
            raise HTTPException(
                status_code=502,
                detail=(
                    f"The request could not be processed by provider "
                    f"'{image_request.provider}' for model '{image_request.model}'. "
                    f"{friendly_error(exc)}"
                ),
            )

        response = ImageResponse(
            provider=image_request.provider,
            model=image_request.model,
            output=result.output,
            mime_type=result.mime_type,
            text=result.text,
            status="completed",
            credential_name=image_request.credential_name,
            size=effective_size,
            quality=effective_quality,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            time_taken=round(time.perf_counter() - start_time, 2),
            ref_id=image_request.ref_id,
            ref_type=image_request.ref_type,
            ref_name=image_request.ref_name,
            action=image_request.action,
        )
        self._record_byok_usage(image_request, user)
        return response

    def _record_byok_usage(self, image_request: ImageRequest, user: User) -> None:
        """Record usage against the caller's key; image models post no platform credits.

        Image models have no backend credit-service enum yet, so usage stays
        unposted until one exists; the failure is never turned into an error
        response because the image already exists.
        """
        if not should_record_byok(image_request.credential_name):
            return

        try:
            service = get_credit_service_type(
                image_request.provider, image_request.model, "service"
            )
            if not service:
                logger.warning(
                    "[LLM-Image] BYOK usage unposted: no credit-service enum for "
                    f"{image_request.provider}/{image_request.model}."
                )
                return
            if _is_text_vision_model(image_request.provider, image_request.model):
                capability = "text"
            elif (
                image_request.operation == "generate"
                and image_request.reference_images
                and not (
                    image_request.provider != "openai"
                    and _is_conversational_image_model(image_request.provider, image_request.model)
                )
            ):
                capability = "image_edit"
            else:
                capability = "image_generation"
            entry = build_byok_entry(
                service,
                image_request.provider,
                image_request.model,
                1,
                "Images",
                image_request.credential_name,
                image_request.ref_type,
                image_request.ref_id,
                image_request.ref_name,
                image_request.action,
                triggered_by_agent=image_request.ref_name,
                space_id=user.space_id,
                display_name=resolve_credential_name(
                    image_request.credential_name,
                    user,
                    provider=image_request.provider,
                    model=image_request.model,
                    capability=capability,
                ),
            )
            post_byok_usage(image_request.provider, [entry], user.access_token)
        except Exception as exc:
            logger.error(f"Failed to post image BYOK usage | error={exc}")
