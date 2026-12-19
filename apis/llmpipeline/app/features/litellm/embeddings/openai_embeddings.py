# OpenAI embeddings for the v2 route, served by the official OpenAI library.
from __future__ import annotations

import asyncio

from fastapi import HTTPException
from openai import OpenAIError

from app.features.auth.authenticated_user import User
from app.features.llm_providers.openai_sdk import EMBEDDING_TIMEOUT_SECONDS, build_client, readable_error
from ..core.credentials import resolve_credentials
from ..core.schemas import EmbeddingRequest


async def embed(req: EmbeddingRequest, input_texts: list[str], user: User) -> tuple[list, int | None]:
    # IMPORTANT NOTE: a BYOK resolve can reach the vault over HTTP; keep it off the event loop.
    resolution = await asyncio.to_thread(
        resolve_credentials,
        req.provider,
        req.credential_name,
        user,
        model=req.model,
        capability="embedding",
    )
    # Carry the resolved vault credential name for BYOK usage attribution.
    req.credential_name = resolution.credential_name
    api_key = resolution.kwargs.get("api_key")
    kwargs: dict = {"model": req.model, "input": input_texts, "encoding_format": req.encoding_format}
    if req.dimensions:
        kwargs["dimensions"] = req.dimensions
    try:
        async with build_client(api_key, resolution.kwargs.get("api_base"), EMBEDDING_TIMEOUT_SECONDS) as client:
            response = await client.embeddings.create(**kwargs)
    except OpenAIError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Provider '{req.provider}' failed to compute embeddings for model '{req.model}'. {readable_error(error, api_key)}",
        ) from error
    usage = response.usage
    return [item.embedding for item in response.data], (usage.prompt_tokens or usage.total_tokens)
