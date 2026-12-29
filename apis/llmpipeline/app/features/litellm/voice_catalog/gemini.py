"""Live Gemini voices, and the languages they cover."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import HTTPException

from .catalog import GEMINI_SPEECH_VOICE_IDS, language_name
from .provider_http import (
    ProviderCredential,
    fetch_provider_json,
    raise_provider_error,
    validated_catalog_base,
)
from .schemas import LanguageInfo, VoiceCapability, VoiceInfo

_MAX_CATALOG_PAGES = 50
_API_SUFFIXES = ("/openai", "/v1beta", "/v1alpha", "/v1")
# IMPORTANT NOTE: older TTS models and, as far as verified, Gemini Live accept
# only the speech voices; the library and custom voices need these TTS models.
_LIBRARY_VOICE_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")


async def fetch_voices(credential: ProviderCredential) -> list[dict[str, Any]]:
    """Return every voice the credential can see, custom voices included."""
    voices: list[dict[str, Any]] = []
    token: str | None = None
    seen_tokens: set[str] = set()
    for _ in range(_MAX_CATALOG_PAGES):
        params = {"page_size": "1000"}
        if token:
            params["page_token"] = token
        try:
            payload = await _fetch_gemini(f"/v1beta/voices?{urlencode(params)}", credential)
        except Exception as error:
            raise_provider_error("Gemini", "voice catalog", error)
        if not isinstance(payload, dict) or not isinstance(payload.get("voices"), list):
            raise HTTPException(
                status_code=502,
                detail="The Gemini voice catalog returned an invalid response.",
            )
        voices.extend(
            item for item in payload["voices"] if isinstance(item, dict) and item.get("id")
        )
        token = payload.get("next_page_token")
        if not token:
            return voices
        if not isinstance(token, str) or token in seen_tokens:
            raise HTTPException(
                status_code=502,
                detail="The Gemini voice catalog returned a repeated page.",
            )
        seen_tokens.add(token)
    raise HTTPException(
        status_code=502,
        detail="The Gemini voice catalog returned too many pages.",
    )


def languages_of(voices: list[dict[str, Any]]) -> list[LanguageInfo]:
    """Return the base languages of the listed voices, sorted by name."""
    codes = {_base_language(voice.get("language_code")) for voice in voices} - {""}
    return sorted(
        (LanguageInfo(id=code, name=language_name(code)) for code in codes),
        key=lambda language: language.name,
    )


def voices_for(
    voices: list[dict[str, Any]],
    model: str,
    capability: VoiceCapability,
    language: str,
) -> list[VoiceInfo]:
    """Return the voices the model can use for a language: custom, speech, then library."""
    library_allowed = capability == "tts" and model.split("/")[-1].lower().startswith(
        _LIBRARY_VOICE_MODELS
    )
    custom: list[VoiceInfo] = []
    speech: list[VoiceInfo] = []
    library: list[VoiceInfo] = []
    for voice in voices:
        voice_id = str(voice["id"])
        name = str(voice.get("display_name") or voice_id)
        if voice.get("type") != "prebuilt":
            if library_allowed:
                custom.append(VoiceInfo(id=voice_id, name=f"{name} (Custom)"))
        elif voice_id.lower() in GEMINI_SPEECH_VOICE_IDS:
            speech.append(VoiceInfo(id=voice_id, name=name))
        elif library_allowed and _base_language(voice.get("language_code")) == language:
            traits = ", ".join(
                str(voice[key]) for key in ("accent", "gender") if voice.get(key)
            )
            library.append(VoiceInfo(id=voice_id, name=f"{name} ({traits})" if traits else name))
    return custom + speech + library


def _base_language(code: object) -> str:
    return str(code or "").split("-")[0].lower()


async def _fetch_gemini(path: str, credential: ProviderCredential):
    root = validated_catalog_base(credential.api_base, "Gemini").rstrip("/")
    for suffix in _API_SUFFIXES:
        root = root.removesuffix(suffix)
    return await fetch_provider_json(
        f"{root}{path}", credential, {"x-goog-api-key": credential.api_key}, "Gemini"
    )
