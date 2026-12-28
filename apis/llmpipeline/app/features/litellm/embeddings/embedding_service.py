# Embeddings orchestration for the LLM Providers v2 feature.
from __future__ import annotations

import time

from fastapi import HTTPException

from app.core.logger import log_exception, logger
from app.features.auth.authenticated_user import User

from ..core.credit_utils import (
    agent_has_fixed_credits,
    build_byok_entry,
    build_credit_entry,
    check_sufficient_credits,
    post_byok_usage,
    post_platform_credit_usage,
    should_record_byok,
)
from ..core.credentials import resolve_credential_name
from ..core.litellm_service import litellm_service
from ..core.provider_registry import get_credit_service_type, should_post_usage, validate_model
from ..core.schemas import EmbeddingRequest, EmbeddingResponse
from app.features.llm_providers.openrouter import embeddings as openrouter_embeddings
from app.features.llm_providers.provider_dispatcher import decide
from . import gemini_embeddings, openai_embeddings


def _normalize_input(input_value) -> list[str]:
    if isinstance(input_value, str):
        return [input_value]
    if not input_value:
        raise HTTPException(status_code=422, detail="Embedding input must not be empty.")
    return [str(i) for i in input_value]


def _estimate_tokens(texts: list[str]) -> int:
    # Rough heuristic: ~4 chars per token. Used when the provider does not return usage.
    return max(sum(max(1, len(t) // 4) for t in texts), 0)


class EmbeddingService:
    def __init__(self) -> None:
        self._litellm = litellm_service

    async def embed(self, req: EmbeddingRequest, user: User) -> EmbeddingResponse:
        req.provider = decide(req.provider, req.credential_name)
        validate_model(req.provider, req.model, req.credential_name)
        if should_post_usage(req.credential_name) and not get_credit_service_type(req.provider, req.model, "service"):
            raise HTTPException(
                status_code=400,
                detail=f"Model '{req.model}' is not available on platform credits. Use your own credential.",
            )

        check_sufficient_credits(req.credential_name, req.provider, user.access_token)
        texts = _normalize_input(req.input)
        start = time.perf_counter()

        try:
            if req.provider in ("openai", "gemini"):
                adapter = openai_embeddings if req.provider == "openai" else gemini_embeddings
                embeddings, input_tokens = await adapter.embed(req, texts, user)
            elif req.provider == "openrouter":
                embeddings, input_tokens = await openrouter_embeddings.embed(req, texts, user)
            else:
                result = await self._litellm.embed(
                    req,
                    input_texts=texts,
                    user=user,
                )
                data = getattr(result, "data", None) or []
                embeddings = [d.get("embedding") or d.get("embedding", []) for d in data] \
                    if data and isinstance(data[0], dict) else [d.embedding for d in data]
                usage = getattr(result, "usage", None) or {}
                input_tokens = usage.get("prompt_tokens") or usage.get("total_tokens")
        except HTTPException:
            raise
        except Exception as e:
            log_exception(logger, e, f"[LLM-V2] embedding error: ")
            return EmbeddingResponse(
                provider=req.provider,
                model=req.model,
                embeddings=[],
                status="failed",
                error=str(e),
            )

        if input_tokens is None:
            input_tokens = _estimate_tokens(texts)

        response = EmbeddingResponse(
            provider=req.provider,
            model=req.model,
            embeddings=embeddings,
            time_taken=round(time.perf_counter() - start, 2),
            input_tokens=input_tokens,
            credential_name=req.credential_name,
            status="completed",
        )

        self._post_credit_usage(req, response, user)
        self._post_byok_usage(req, response, user)
        return response

    def _post_credit_usage(self, req: EmbeddingRequest, resp: EmbeddingResponse, user: User) -> None:
        if not should_post_usage(req.credential_name):
            return
        # Skip token-based deduction when the agent has a fixed-credits override.
        if agent_has_fixed_credits(req.reference_id, user.access_token):
            logger.debug(f"[LLM-V2] Skipping platform credit usage for agent {req.reference_id} (fixed credits).")
            return
        try:
            service = get_credit_service_type(req.provider, req.model, "service")
            if not service:
                return
            entry = build_credit_entry(
                service,
                resp.input_tokens or 0,
                req.reference_type,
                req.reference_id,
                req.reference_name,
                req.action,
                space_id=user.space_id,
            )
            post_platform_credit_usage(req.provider, [entry], user.access_token)
        except Exception as e:
            logger.warning(f"[LLM-V2] Failed to post embedding credit usage: {e}")

    def _post_byok_usage(self, req: EmbeddingRequest, resp: EmbeddingResponse, user: User) -> None:
        # Only post usage for BYOK requests (caller's own key).
        if not should_record_byok(req.credential_name):
            return
        try:
            service = get_credit_service_type(req.provider, req.model, "service")
            if not service:
                return
            entry = build_byok_entry(
                service,
                req.provider,
                req.model,
                resp.input_tokens or 0,
                "Tokens",
                req.credential_name,
                req.reference_type,
                req.reference_id,
                req.reference_name,
                req.action,
                space_id=user.space_id,
                display_name=resolve_credential_name(
                    req.credential_name,
                    user,
                    provider=req.provider,
                    model=req.model,
                    capability="embedding",
                ),
            )
            post_byok_usage(req.provider, [entry], user.access_token)
        except Exception as e:
            logger.warning(f"[LLM-V2] Failed to post embedding BYOK usage: {e}")


embedding_service = EmbeddingService()
