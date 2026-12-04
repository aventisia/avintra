# API routes for the LiteLLM video generation capability.
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.logger import logger
from app.dependencies.authorize import authorize
from app.features.auth.authenticated_user import User

from ..core.provider_registry import normalize_provider, validate_model, validate_provider
from ..core.schemas import (
    VIDEO_EMPTY_PROMPT_MESSAGE,
    VideoContentResponse,
    VideoJobResponse,
    VideoOptionsResponse,
    VideoStartRequest,
)
from . import job_store
from .options import options_for, validate_options

router = APIRouter(tags=["LiteLLM Video"])


@router.get("/v2/llm/videos/options", response_model=VideoOptionsResponse)
async def video_options(
    provider: str = Query(default=""),
    model: str = Query(default=""),
    _user: User = Depends(authorize()),
):
    opts = options_for(provider, model)
    return VideoOptionsResponse(
        durations=list(opts["durations"]),  # type: ignore[arg-type]
        shapes=list(opts["shapes"]),  # type: ignore[arg-type]
        qualities=list(opts["qualities"]),  # type: ignore[arg-type]
        supports_start_image=bool(opts["supports_start_image"]),
    )


@router.post("/v2/llm/videos/generate", response_model=VideoJobResponse)
async def generate_video(req: VideoStartRequest, _user: User = Depends(authorize())):
    from ..core.credentials import is_byok
    from ..core.litellm_service import litellm_service

    provider = normalize_provider(req.provider)
    if not (req.prompt or "").strip():
        raise HTTPException(status_code=400, detail=VIDEO_EMPTY_PROMPT_MESSAGE)
    if not is_byok(req.credential_name):
        raise HTTPException(status_code=400, detail="Video generation needs workspace credentials. Attach a provider credential and try again.")
    validate_provider(provider, req.credential_name)
    validate_model(provider, req.model, req.credential_name)
    validate_options(req.model, req.duration, req.shape, req.quality)

    tenant_id = str(_user.tenant_id or "")
    user_id = str(_user.user_id)
    # IMPORTANT NOTE: download the https start image server-side through the
    # same hardened fetch as Image AI so private/internal hosts never load.
    start_bytes: bytes | None = None
    duration_text = str(req.duration).strip() if req.duration is not None else None
    if duration_text == "":
        duration_text = None
    if (req.start_image or "").strip():
        from ..images.litellm_image_provider import load_reference_image
        from ..core.schemas import IMAGE_REFERENCE_MAX_TOTAL_BYTES

        start_bytes = await load_reference_image(req.start_image.strip())
        if len(start_bytes) > IMAGE_REFERENCE_MAX_TOTAL_BYTES:
            from ..core.schemas import IMAGE_REFERENCE_LIMIT_MESSAGE

            raise HTTPException(status_code=400, detail=IMAGE_REFERENCE_LIMIT_MESSAGE)
    job = job_store.create_job(tenant_id, user_id, provider, req.model, req.credential_name)
    try:
        provider_job_id = await litellm_service.generate_video(
            provider,
            req.model,
            prompt=req.prompt.strip(),
            start_image_bytes=start_bytes,
            duration=duration_text,
            shape=req.shape,
            quality=req.quality,
            credential_name=req.credential_name,
            user=_user,
        )
    except HTTPException as e:
        job_store.update_job(job.job_id, str(_user.tenant_id or ""), str(_user.user_id), stage="failed", error=str(e.detail))
        raise
    except Exception as e:
        logger.error(f"Error starting video generation: {e}")
        job_store.update_job(job.job_id, str(_user.tenant_id or ""), str(_user.user_id), stage="failed", error="The video request could not be started.")
        raise HTTPException(status_code=502, detail="The video request could not be started.")
    job_store.update_job(job.job_id, str(_user.tenant_id or ""), str(_user.user_id), provider_job_id=provider_job_id, stage="generating")
    return VideoJobResponse(job_id=job.job_id, stage="generating", provider=provider, model=req.model)


@router.get("/v2/llm/videos/{job_id}", response_model=VideoJobResponse)
async def video_status(job_id: str, _user: User = Depends(authorize())):
    from ..core.litellm_service import litellm_service

    job = job_store.get_job(job_id, str(_user.tenant_id or ""), str(_user.user_id))
    if not job:
        raise HTTPException(status_code=404, detail="The video job is no longer available. Start a new run.")
    if job.stage in ("completed", "failed", "cancelled"):
        return VideoJobResponse(job_id=job.job_id, stage=job.stage, progress=job.progress, provider=job.provider, model=job.model, error=job.error)
    try:
        stage, progress = await litellm_service.get_video_status(job.provider, job.model, job.provider_job_id or "", _user, credential_name=job.credential_name)
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"Error reading video status: {e}")
        raise HTTPException(status_code=502, detail="The video status could not be read.")
    job_store.update_job(job.job_id, str(_user.tenant_id or ""), str(_user.user_id), stage=stage, progress=progress)
    return VideoJobResponse(job_id=job.job_id, stage=stage, progress=progress, provider=job.provider, model=job.model)


@router.post("/v2/llm/videos/{job_id}/cancel", response_model=VideoJobResponse)
async def cancel_video(job_id: str, _user: User = Depends(authorize())):
    job = job_store.get_job(job_id, str(_user.tenant_id or ""), str(_user.user_id))
    if not job:
        raise HTTPException(status_code=404, detail="The video job is no longer available. Start a new run.")
    job_store.update_job(job.job_id, str(_user.tenant_id or ""), str(_user.user_id), stage="cancelled")
    return VideoJobResponse(job_id=job.job_id, stage="cancelled", provider=job.provider, model=job.model)


@router.get("/v2/llm/videos/{job_id}/content", response_model=VideoContentResponse)
async def video_content(job_id: str, _user: User = Depends(authorize())):
    from ..core.litellm_service import litellm_service

    from ..core.workspace_files import save_video_to_workspace

    job = job_store.get_job(job_id, str(_user.tenant_id or ""), str(_user.user_id))
    if not job:
        raise HTTPException(status_code=404, detail="The video job is no longer available. Start a new run.")
    if job.file_url:
        return VideoContentResponse(job_id=job.job_id, file_url=job.file_url, mime_type=job.mime_type, provider=job.provider, model=job.model)
    try:
        raw = await litellm_service.download_video(job.provider, job.model, job.provider_job_id or "", _user, credential_name=job.credential_name)
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"Error downloading video: {e}")
        raise HTTPException(status_code=502, detail="The finished clip could not be collected.")
    file_url = await save_video_to_workspace(raw, "video-ai.mp4", _user)
    job_store.update_job(job.job_id, str(_user.tenant_id or ""), str(_user.user_id), stage="completed", file_url=file_url)
    return VideoContentResponse(job_id=job.job_id, file_url=file_url, mime_type="video/mp4", provider=job.provider, model=job.model)
