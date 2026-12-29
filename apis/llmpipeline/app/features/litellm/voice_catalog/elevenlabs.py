"""Live ElevenLabs model languages and account voices."""
from __future__ import annotations

from urllib.parse import urlencode

from fastapi import HTTPException

from .provider_http import (
    ProviderCredential,
    fetch_provider_json,
    raise_provider_error,
    validated_catalog_base,
)
from .schemas import LanguageInfo, VoiceInfo

_MAX_CATALOG_PAGES = 200


async def list_languages(model: str, credential: ProviderCredential) -> list[LanguageInfo]:
    """Return the languages the selected model speaks."""
    payload = await _get("/v1/models", "language catalog", credential)
    languages = _parse_languages(payload, model)
    if languages is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported voice model '{model}' for provider 'elevenlabs'.",
        )
    return languages


async def list_voices(language: str, credential: ProviderCredential) -> list[VoiceInfo]:
    """Return the account voices usable for a language."""
    voices: list[VoiceInfo] = []
    token: str | None = None
    seen_tokens: set[str] = set()
    for _ in range(_MAX_CATALOG_PAGES):
        # IMPORTANT NOTE: the API's `language` parameter matches only a voice's
        # language label, so it would hide multilingual and unlabelled voices.
        params = {"page_size": "100"}
        if token:
            params["next_page_token"] = token
        payload = await _get(f"/v2/voices?{urlencode(params)}", "voice catalog", credential)
        if not isinstance(payload, dict) or not isinstance(payload.get("voices"), list):
            raise HTTPException(
                status_code=502,
                detail="The ElevenLabs voice catalog returned an invalid response.",
            )
        voices.extend(_parse_voices(payload["voices"], language))
        if payload.get("has_more") is not True:
            return voices
        next_token = payload.get("next_page_token")
        if not isinstance(next_token, str) or not next_token.strip():
            raise HTTPException(
                status_code=502,
                detail="The ElevenLabs voice catalog returned an incomplete page.",
            )
        if next_token in seen_tokens:
            raise HTTPException(
                status_code=502,
                detail="The ElevenLabs voice catalog returned a repeated page.",
            )
        seen_tokens.add(next_token)
        token = next_token
    raise HTTPException(
        status_code=502,
        detail="The ElevenLabs voice catalog returned too many pages.",
    )


async def _get(path: str, catalog: str, credential: ProviderCredential):
    try:
        return await _fetch_elevenlabs(path, credential)
    except Exception as error:
        raise_provider_error("ElevenLabs", catalog, error)


def _root(api_base: str) -> str:
    base = api_base.rstrip("/")
    for suffix in ("/v1", "/v2"):
        if base.endswith(suffix):
            return base[: -len(suffix)]
    return base


async def _fetch_elevenlabs(path: str, credential: ProviderCredential):
    root = _root(validated_catalog_base(credential.api_base, "ElevenLabs"))
    return await fetch_provider_json(
        f"{root}{path}", credential, {"xi-api-key": credential.api_key}, "ElevenLabs"
    )


def _base_language(value: object) -> str:
    return str(value or "").strip().lower().replace("_", "-").split("-")[0]


def _usable_for(item: dict, language: str) -> bool:
    labels = item.get("labels")
    verified = item.get("verified_languages")
    tags = [labels.get("language")] if isinstance(labels, dict) else []
    if isinstance(verified, list):
        tags.extend(entry.get("language") for entry in verified if isinstance(entry, dict))
    known = {_base_language(tag) for tag in tags} - {""}
    return not known or _base_language(language) in known


def _parse_voices(items: list, language: str) -> list[VoiceInfo]:
    voices: list[VoiceInfo] = []
    for item in items:
        if not isinstance(item, dict) or not _usable_for(item, language):
            continue
        voice_id = item.get("voice_id")
        name = item.get("name")
        if not voice_id or not name:
            continue
        sample = item.get("preview_url")
        voices.append(
            VoiceInfo(
                id=str(voice_id),
                name=str(name),
                sample=str(sample) if sample else None,
            )
        )
    return voices


def _parse_languages(payload, model: str) -> list[LanguageInfo] | None:
    if not isinstance(payload, list):
        raise HTTPException(
            status_code=502,
            detail="The ElevenLabs language catalog returned an invalid response.",
        )

    model_id = model.split("/")[-1].lower()
    for item in payload:
        if not isinstance(item, dict):
            continue
        if str(item.get("model_id") or "").lower() != model_id:
            continue

        items = item.get("languages")
        if items is None:
            return []
        if not isinstance(items, list):
            raise HTTPException(
                status_code=502,
                detail="The ElevenLabs language catalog returned an invalid response.",
            )

        languages: list[LanguageInfo] = []
        seen: set[str] = set()
        for language in items:
            if not isinstance(language, dict):
                continue
            language_id = language.get("language_id")
            name = language.get("name")
            if not language_id or not name:
                continue
            key = str(language_id)
            if key in seen:
                continue
            seen.add(key)
            languages.append(LanguageInfo(id=key, name=str(name)))
        return languages

    return None
