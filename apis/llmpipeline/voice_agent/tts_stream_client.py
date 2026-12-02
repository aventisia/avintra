"""HTTP client for the internal streaming TTS endpoint.

The voice worker runs in its own process, so it reaches the API's provider
stream through the nginx ``APP_BASE_URL`` endpoint instead of calling
ElevenLabs in-process. The bearer token authenticates; the space and env
headers restore the scoping the endpoint needs for vault and credit calls.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx

from app.core.config import voice_tts_stream_url
from app.core.http_clients import async_httpx_client
from app.features.auth.authenticated_user import User
from app.features.litellm.core.schemas import TTSRequest


async def stream_tts_sentence(
    request: TTSRequest, user: User
) -> AsyncIterator[bytes]:
    """Yield one sentence's raw PCM chunks as the API streams them."""

    headers = {"Authorization": f"Bearer {user.access_token}"}
    if user.space_id:
        headers["X-Space-Id"] = user.space_id
    if user.env_type:
        headers["X-Env-Type"] = user.env_type
    async with async_httpx_client().stream(
        "POST",
        voice_tts_stream_url(),
        json=request.model_dump(mode="json"),
        headers=headers,
        timeout=httpx.Timeout(30.0, connect=5.0),
    ) as response:
        response.raise_for_status()
        async for chunk in response.aiter_bytes():
            yield chunk
