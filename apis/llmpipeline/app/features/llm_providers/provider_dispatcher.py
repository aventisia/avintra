# One decision point for which provider serves a text-generation or embedding request.
from __future__ import annotations

from app.features.litellm.core.provider_registry import normalize_provider, validate_provider


def decide(provider: str, credential_name: str | None = None) -> str:
    canonical = normalize_provider(provider)
    validate_provider(canonical, credential_name)
    return canonical


def get_provider_for_request(provider: str, credential_name: str | None = None):
    from .llm_providers_factory import get_llm_provider

    return get_llm_provider(decide(provider, credential_name))
