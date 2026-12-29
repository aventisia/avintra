"""Voice and language catalogs for the LiteLLM TTS and realtime paths."""
from __future__ import annotations

import os
from typing import cast

from fastapi import HTTPException

from app.core.config import settings
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import CredentialResolution, resolve_credentials
from app.features.litellm.core.provider_registry import (
    capability_for_model,
    normalize_provider,
)

from . import elevenlabs, gemini
from .catalog import PROVIDERS_BY_CAPABILITY, static_languages, static_voices
from .provider_http import ProviderCredential
from .schemas import (
    LanguageInfo,
    LanguagesResponse,
    VoiceCapability,
    VoicesResponse,
)

_VOICE_CAPABILITIES = frozenset({"tts", "realtime"})
_PROVIDER_LABELS = {
    "openai": "OpenAI",
    "azure": "Azure",
    "elevenlabs": "ElevenLabs",
    "gemini": "Gemini",
}


class VoiceCatalogService:
    """Resolve voices and languages for a selected provider and model."""

    async def list_voices(
        self,
        provider: str,
        model: str,
        capability: str | None,
        credential_name: str | None,
        language: str | None,
        user: User,
    ) -> VoicesResponse:
        """Return the voices for a provider/model, capability, and language."""
        provider, model, capability = self._resolve(provider, model, capability)
        selected_language = (language or "").strip()
        if not selected_language:
            raise HTTPException(status_code=400, detail="Language is required.")

        resolution = self._resolution(provider, model, capability, credential_name, user)
        if provider == "gemini":
            listed = await gemini.fetch_voices(_live_credential(provider, resolution))
            _require_offered(gemini.languages_of(listed), selected_language, provider, model)
            voices = gemini.voices_for(listed, model, capability, selected_language)
        elif provider == "elevenlabs":
            credential = _live_credential(provider, resolution)
            languages = await elevenlabs.list_languages(model, credential)
            _require_offered(languages, selected_language, provider, model)
            voices = await elevenlabs.list_voices(selected_language, credential)
        else:
            _require_key(provider, resolution)
            _require_offered(
                static_languages(provider, capability), selected_language, provider, model
            )
            voices = static_voices(provider, model, capability)

        return VoicesResponse(
            provider=provider,
            model=model,
            capability=capability,
            voices=voices,
            count=len(voices),
        )

    async def list_languages(
        self,
        provider: str,
        model: str,
        capability: str | None,
        credential_name: str | None,
        user: User,
    ) -> LanguagesResponse:
        """Return the languages supported by a provider/model voice."""
        provider, model, capability = self._resolve(provider, model, capability)
        resolution = self._resolution(provider, model, capability, credential_name, user)
        if provider == "gemini":
            listed = await gemini.fetch_voices(_live_credential(provider, resolution))
            languages = gemini.languages_of(listed)
        elif provider == "elevenlabs":
            languages = await elevenlabs.list_languages(
                model, _live_credential(provider, resolution)
            )
        else:
            _require_key(provider, resolution)
            languages = static_languages(provider, capability)
        return LanguagesResponse(
            provider=provider,
            model=model,
            capability=capability,
            languages=languages,
            count=len(languages),
        )

    def _resolve(
        self,
        provider: str,
        model: str,
        capability: str | None,
    ) -> tuple[str, str, VoiceCapability]:
        normalized_provider = normalize_provider((provider or "").strip())
        if not normalized_provider:
            raise HTTPException(status_code=400, detail="Provider is required.")

        normalized_model = (model or "").strip()
        if not normalized_model:
            raise HTTPException(status_code=400, detail="Model is required.")

        resolved_capability = self._capability(capability, normalized_model)
        supported = PROVIDERS_BY_CAPABILITY[resolved_capability]
        if normalized_provider not in supported:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unsupported voice provider '{normalized_provider}' for "
                    f"{resolved_capability}. Supported providers: "
                    f"{', '.join(supported)}."
                ),
            )

        known_capability = _model_capability(normalized_model)
        if (
            known_capability
            and known_capability != resolved_capability
            and not _realtime_chat_model(
                normalized_provider,
                resolved_capability,
                known_capability,
            )
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Model '{normalized_model}' is not a {resolved_capability} "
                    f"model for provider '{normalized_provider}'."
                ),
            )

        return normalized_provider, normalized_model, resolved_capability

    def _capability(self, value: str | None, model: str) -> VoiceCapability:
        if value:
            normalized = value.strip().lower()
            if normalized not in _VOICE_CAPABILITIES:
                raise HTTPException(
                    status_code=400,
                    detail="Voice capability must be 'tts' or 'realtime'.",
                )
            return cast(VoiceCapability, normalized)

        return "realtime" if _model_capability(model) == "realtime" else "tts"

    def _resolution(
        self,
        provider: str,
        model: str,
        capability: VoiceCapability,
        credential_name: str | None,
        user: User,
    ) -> CredentialResolution:
        cleaned = str(credential_name).strip() if credential_name else ""
        try:
            return resolve_credentials(
                provider,
                cleaned or None,
                user,
                model=model,
                capability=capability,
            )
        except HTTPException:
            raise
        except Exception as error:
            logger.warning(
                "[LLM-V2] %s credentials unavailable: %s",
                _PROVIDER_LABELS.get(provider, provider),
                type(error).__name__,
            )
            raise HTTPException(
                status_code=502,
                detail="The selected credential could not be loaded. Try again later.",
            ) from error


def _require_key(provider: str, resolution: CredentialResolution) -> str:
    kwargs = getattr(resolution, "kwargs", None)
    api_key = str(kwargs.get("api_key") or "").strip() if isinstance(kwargs, dict) else ""
    # IMPORTANT NOTE: Azure has no platform setting; LiteLLM reads its
    # environment key itself, so the resolution carries none.
    if not api_key and provider == "azure" and resolution.uses_platform_credentials:
        api_key = os.environ.get("AZURE_API_KEY", "")
    if not api_key:
        raise HTTPException(status_code=400, detail="No valid credentials found.")
    return api_key


def _live_credential(provider: str, resolution: CredentialResolution) -> ProviderCredential:
    api_key = _require_key(provider, resolution)
    api_base = str(resolution.kwargs.get("api_base") or "").strip()
    default_base = (
        settings.ELEVENLABS_API_URL if provider == "elevenlabs" else settings.GEMINI_API_URL
    )
    return ProviderCredential(
        api_base=api_base or default_base,
        api_key=api_key,
        platform_address=resolution.uses_platform_credentials or not api_base,
    )


def _require_offered(
    languages: list[LanguageInfo], language: str, provider: str, model: str
) -> None:
    if not any(entry.id == language for entry in languages):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Language '{language}' is not supported by provider "
                f"'{provider}' for model '{model}'."
            ),
        )


def _model_capability(model: str) -> str | None:
    known = capability_for_model(model)
    if known:
        return known

    name = model.split("/")[-1].lower()
    if "realtime" in name or "native-audio" in name or name.startswith("gemini-live"):
        return "realtime"
    if name.startswith("scribe") or "transcribe" in name:
        return "stt"
    if "tts" in name or name.startswith("eleven_"):
        return "tts"
    return None


def _realtime_chat_model(
    provider: str,
    capability: str,
    known_capability: str,
) -> bool:
    # IMPORTANT NOTE: Gemini Live reuses chat model IDs, and Azure deployments
    # may be named after their base model, so a LiteLLM "text" mode does not
    # prove the model is unusable for realtime voice.
    return (
        capability == "realtime"
        and known_capability == "text"
        and provider in {"gemini", "azure"}
    )


voice_catalog_service = VoiceCatalogService()
