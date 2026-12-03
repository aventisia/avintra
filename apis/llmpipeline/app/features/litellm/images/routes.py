# API routes for the LiteLLM Image generation/edit capability.
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.core.logger import logger
from app.dependencies.authorize import authorize
from app.features.auth.authenticated_user import User

from ..core.schemas import ImageRequest, ImageResponse
from .litellm_image_provider import LiteLLMImageProvider

router = APIRouter(tags=["LiteLLM Image"])


@router.post("/v2/llm/images/generate", response_model=ImageResponse)
async def generate_image(
    req: ImageRequest,
    _user: User = Depends(authorize()),
):
    """Generate an image, or edit the supplied reference images, via LiteLLM.

    One route covers both modes: any reference image switches the provider call
    from generation to editing. Each run returns exactly one image inline as a
    data URL.
    """
    try:
        # Normalize credential_name:
        # - Convert to string and trim surrounding whitespace.
        # - Treat None, empty strings, and whitespace-only values as "no credential".
        raw = req.credential_name
        if raw:
            cleaned = str(raw).strip()
            if cleaned:
                req.credential_name = cleaned
            else:
                req.credential_name = None
        else:
            req.credential_name = None

        provider = LiteLLMImageProvider()
        return await provider.generate(req, _user)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in LiteLLM image generation: {e}")
        raise HTTPException(status_code=500, detail="Error in image generation.")
