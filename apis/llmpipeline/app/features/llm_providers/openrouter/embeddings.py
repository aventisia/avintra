# OpenRouter embeddings for the v2 route, served by the official OpenAI library.
from __future__ import annotations

import asyncio

from fastapi import HTTPException

from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import resolve_credentials
from app.features.litellm.core.provider_registry import normalize_openrouter_model_id
from app.features.litellm.core.schemas import EmbeddingRequest
from app.utils.errors import one_line

from .sdk import EMBEDDING_TIMEOUT_SECONDS, build_client, readable_error, response_dict


def _embedding_values(response) -> tuple[list, object | None]:
    if not isinstance(response, dict) and hasattr(response, "data"):
        data = getattr(response, "data") or []
        usage = getattr(response, "usage", None)
    else:
        dumped = response_dict(response)
        data = dumped.get("data") or []
        usage = dumped.get("usage")
    embeddings = []
    for item in data:
        embedding = item.get("embedding") if isinstance(item, dict) else getattr(item, "embedding", None)
        if embedding is not None:
            embeddings.append(embedding)
    return embeddings, usage


def _usage_value(usage, name: str):
    if usage is None:
        return None
    if isinstance(usage, dict):
        return usage.get(name)
    return getattr(usage, name, None)


async def embed(req: EmbeddingRequest, input_texts: list[str], user: User) -> tuple[list, int | None]:
    api_key = None
    try:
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
        kwargs: dict = {
            "model": normalize_openrouter_model_id(req.model),
            "input": input_texts,
            "encoding_format": req.encoding_format,
        }
        if req.dimensions:
            kwargs["dimensions"] = req.dimensions
        async with build_client(api_key, resolution.kwargs.get("api_base"), EMBEDDING_TIMEOUT_SECONDS) as client:
            response = await client.embeddings.create(**kwargs)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=one_line(
                f"Provider '{req.provider}' failed to compute embeddings for model '{req.model}'. {readable_error(error, api_key)}"
            ),
        ) from error
    embeddings, usage = _embedding_values(response)
    return embeddings, (_usage_value(usage, "prompt_tokens") or _usage_value(usage, "total_tokens"))
