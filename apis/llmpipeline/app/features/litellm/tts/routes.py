# API routes for the LiteLLM Text-to-Speech capability.
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import aclosing

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.core.logger import logger
from app.dependencies.authorize import authorize
from app.features.auth.authenticated_user import User

from ..core.schemas import TTSRequest, TTSResponse
from .litellm_tts_provider import LiteLLMTTSProvider

router = APIRouter(tags=["LiteLLM Text-to-Speech"])


def _trim_credential_name(req: TTSRequest) -> None:
    raw = req.credential_name
    cleaned = str(raw).strip() if raw else ""
    req.credential_name = cleaned or None


async def _prepend(first: bytes, stream: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    async with aclosing(stream):
        yield first
        async for chunk in stream:
            yield chunk


@router.post("/v2/llm/tts/synthesize", response_model=TTSResponse)
async def synthesize_tts(
    req: TTSRequest,
    _user: User = Depends(authorize()),
):
    """Text-to-Speech via LiteLLM (non-streaming).

    Coexists with the ElevenLabs `/tts/synthesize` endpoint under a distinct
    `/v2/llm/tts/*` path.
    """
    try:
        _trim_credential_name(req)

        # All TTS providers (including ElevenLabs) go through LiteLLM.
        provider = LiteLLMTTSProvider()
        return await provider.synthesize(req, _user)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in LiteLLM text-to-speech synthesis: {e}")
        raise HTTPException(status_code=500, detail="Error in text-to-speech synthesis.")


@router.post("/v2/llm/tts/stream")
async def stream_tts(
    req: TTSRequest,
    _user: User = Depends(authorize(allow_voice_worker=True)),
):
    """Stream raw PCM for one voice sentence.

    Prefetches the first chunk so a preflight or provider failure is a real
    error response instead of a 200 that closes before any audio. A failure
    after the first chunk yields a truncated 200; the voice worker stops the
    sentence without replaying it.
    """
    _trim_credential_name(req)

    provider = LiteLLMTTSProvider()
    stream = provider.stream_synthesize(req, _user)
    try:
        first = await anext(stream)
    except StopAsyncIteration:
        raise HTTPException(
            status_code=502,
            detail="Streaming text-to-speech synthesis produced no audio.",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in LiteLLM streaming text-to-speech synthesis: {e}")
        raise HTTPException(
            status_code=502,
            detail="Streaming text-to-speech synthesis failed.",
        )

    return StreamingResponse(
        _prepend(first, stream),
        media_type="audio/pcm",
        headers={
            "X-Audio-Format": "pcm_s16le",
            "X-Sample-Rate": "24000",
            "X-Channels": "1",
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )
