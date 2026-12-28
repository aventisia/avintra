# Gemini embeddings for the v2 route, served by the official google-genai library.
from __future__ import annotations

from fastapi import HTTPException
from google.genai import types

from app.features.auth.authenticated_user import User
from app.features.llm_providers.gemini_sdk import (
    EMBEDDING_TIMEOUT_SECONDS,
    close_client,
    embedding_contents,
    embedding_vectors,
    readable_error,
    resolve_client,
    usage_from_response,
)
from ..core.schemas import EmbeddingRequest


async def embed(req: EmbeddingRequest, input_texts: list[str], user: User) -> tuple[list, int | None]:
    client = None
    api_key = None
    try:
        client, api_key, credential_name = await resolve_client(
            req.provider,
            req.credential_name,
            user,
            model=req.model,
            capability="embedding",
            timeout=EMBEDDING_TIMEOUT_SECONDS,
        )
        req.credential_name = credential_name
        config = (
            types.EmbedContentConfig(output_dimensionality=req.dimensions)
            if req.dimensions
            else None
        )
        response = await client.aio.models.embed_content(
            model=req.model,
            contents=embedding_contents(input_texts),
            config=config,
        )
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=(
                f"Provider '{req.provider}' failed to compute embeddings for model '{req.model}'. "
                f"{readable_error(error, api_key)}"
            ),
        ) from error
    finally:
        if client is not None:
            await close_client(client)

    usage = usage_from_response(response)
    return embedding_vectors(response), (usage.input_tokens if usage else None)
