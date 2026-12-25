"""Voice and language catalogs for the LiteLLM TTS and realtime paths."""
from __future__ import annotations

import asyncio
import json
from typing import Any, cast
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.custom_tools.custom_tool_executor import (
    ResponseTooLargeError,
    create_client,
    send_capped_request,
)
from app.features.custom_tools.url_guard import UnsafeUrlError, validate_public_http_url_async
from app.features.litellm.core.credentials import resolve_credentials
from app.features.litellm.core.provider_registry import (
    capability_for_model,
    normalize_provider,
)

from .catalog import PROVIDERS_BY_CAPABILITY, static_languages, static_voices
from .schemas import (
    LanguageInfo,
    LanguagesResponse,
    VoiceCapability,
    VoiceInfo,
    VoicesResponse,
)

_VOICE_CAPABILITIES = frozenset({"tts", "realtime"})
_PROVIDER_TIMEOUT_SECONDS = 10
_MAX_CATALOG_PAGES = 200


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

        credentials = self._elevenlabs_credentials(provider, model, capability, credential_name, user)
        languages = await self._languages(provider, model, capability, credentials)
        if not any(entry.id == selected_language for entry in languages):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Language '{selected_language}' is not supported by provider "
                    f"'{provider}' for model '{model}'."
                ),
            )

        voices = await self._voices(provider, model, capability, selected_language, credentials)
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
        credentials = self._elevenlabs_credentials(provider, model, capability, credential_name, user)
        languages = await self._languages(provider, model, capability, credentials)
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

    def _elevenlabs_credentials(
        self,
        provider: str,
        model: str,
        capability: VoiceCapability,
        credential_name: str | None,
        user: User,
    ) -> tuple[str, str] | None:
        if provider != "elevenlabs":
            return None
        return self._credentials(model, capability, credential_name, user)

    async def _languages(
        self,
        provider: str,
        model: str,
        capability: VoiceCapability,
        credentials: tuple[str, str] | None,
    ) -> list[LanguageInfo]:
        if provider == "elevenlabs":
            return await self._elevenlabs_languages(model, credentials)
        return static_languages(provider, model, capability)

    async def _voices(
        self,
        provider: str,
        model: str,
        capability: VoiceCapability,
        language: str,
        credentials: tuple[str, str] | None,
    ) -> list[VoiceInfo]:
        if provider == "elevenlabs":
            return await self._elevenlabs_voices(model, language, credentials)
        return static_voices(provider, capability)

    def _credentials(
        self,
        model: str,
        capability: VoiceCapability,
        credential_name: str | None,
        user: User,
    ) -> tuple[str, str]:
        cleaned = str(credential_name).strip() if credential_name else ""
        try:
            resolution = resolve_credentials(
                "elevenlabs",
                cleaned or None,
                user,
                model=model,
                capability=capability,
            )
        except HTTPException:
            raise
        except Exception as error:
            logger.warning(
                "[LLM-V2] ElevenLabs credentials unavailable: %s",
                _error_summary(error),
            )
            raise HTTPException(
                status_code=502,
                detail="The selected credential could not be loaded. Try again later.",
            ) from error

        kwargs = getattr(resolution, "kwargs", None)
        if not isinstance(kwargs, dict):
            raise HTTPException(
                status_code=400,
                detail="No valid credentials found.",
            )
        api_key = str(kwargs.get("api_key") or "").strip()
        if not api_key:
            raise HTTPException(status_code=400, detail="No valid credentials found.")
        api_base = str(kwargs.get("api_base") or "").strip()
        if not api_base:
            api_base = settings.ELEVENLABS_API_URL
        return api_base, api_key

    async def _elevenlabs_languages(
        self,
        model: str,
        credentials: tuple[str, str] | None,
    ) -> list[LanguageInfo]:
        if credentials is None:
            raise HTTPException(status_code=400, detail="No valid credentials found.")
        api_base, api_key = credentials
        payload = await self._elevenlabs_get(
            "/v1/models", "language catalog", api_base, api_key
        )
        languages = _parse_elevenlabs_languages(payload, model)
        if languages is None:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported voice model '{model}' for provider 'elevenlabs'.",
            )
        return languages

    async def _elevenlabs_voices(
        self,
        model: str,
        language: str,
        credentials: tuple[str, str] | None,
    ) -> list[VoiceInfo]:
        if credentials is None:
            raise HTTPException(status_code=400, detail="No valid credentials found.")
        api_base, api_key = credentials
        voices: list[VoiceInfo] = []
        token: str | None = None
        seen_tokens: set[str] = set()
        for _ in range(_MAX_CATALOG_PAGES):
            params = {"page_size": "100", "language": language}
            if token:
                params["next_page_token"] = token
            path = f"/v2/voices?{urlencode(params)}"
            payload = await self._elevenlabs_get(
                path, "voice catalog", api_base, api_key
            )
            if not isinstance(payload, dict) or not isinstance(
                payload.get("voices"), list
            ):
                raise HTTPException(
                    status_code=502,
                    detail="The ElevenLabs voice catalog returned an invalid response.",
                )
            voices.extend(_parse_elevenlabs_voices(payload))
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

    async def _elevenlabs_get(
        self, path: str, catalog: str, api_base: str, api_key: str
    ):
        try:
            return await _fetch_elevenlabs(path, api_base, api_key)
        except Exception as error:
            _raise_provider_error("elevenlabs", catalog, error)


def _raise_provider_error(provider: str, catalog: str, error: Exception) -> None:
    label = "ElevenLabs" if provider == "elevenlabs" else provider
    logger.warning(
        "[LLM-V2] %s %s unavailable: %s", label, catalog, _error_summary(error)
    )
    if isinstance(error, HTTPException):
        raise error
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status in {401, 403}:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"The {label} credential was rejected. "
                    "Check the selected credential."
                ),
            ) from error
        if status == 429:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"The {label} voice catalog rate limit was reached. "
                    "Try again later."
                ),
            ) from error
        if 400 <= status < 500:
            raise HTTPException(
                status_code=400,
                detail=f"The {label} voice catalog request was rejected by the provider.",
            ) from error
        raise HTTPException(
            status_code=502,
            detail=f"The {label} voice catalog is unavailable. Try again later.",
        ) from error
    raise HTTPException(
        status_code=502,
        detail=f"The {label} voice catalog is unavailable. Try again later.",
    ) from error


def _error_summary(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"{type(error).__name__} status={error.response.status_code}"
    return type(error).__name__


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


def _elevenlabs_root(api_base: str) -> str:
    base = api_base.rstrip("/")
    for suffix in ("/v1", "/v2"):
        if base.endswith(suffix):
            return base[: -len(suffix)]
    return base


def _validated_catalog_base(api_base: str, label: str) -> str:
    base = api_base.strip()
    try:
        parsed = urlparse(base)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError
        _ = parsed.port
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=f"The {label} credential address is not a valid provider base URL.",
        ) from error
    return base


async def _require_public_catalog_url(url: str, label: str) -> None:
    try:
        await validate_public_http_url_async(url)
    except UnsafeUrlError as error:
        raise HTTPException(
            status_code=400,
            detail=f"The {label} credential address must be a public http(s) address.",
        ) from error


async def _fetch_provider_json(
    url: str, headers: dict[str, str], label: str
) -> Any:
    parsed = urlparse(url)
    request_url = urlunparse(parsed._replace(query=""))
    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    try:
        async with asyncio.timeout(_PROVIDER_TIMEOUT_SECONDS):
            async with create_client() as client:
                status_code, content = await send_capped_request(
                    client,
                    method="GET",
                    url=request_url,
                    headers=headers,
                    params=query_params,
                    json_body=None,
                )
    except UnsafeUrlError as error:
        raise HTTPException(
            status_code=400,
            detail=f"The {label} credential address must be a public http(s) address.",
        ) from error
    except httpx.InvalidURL as error:
        raise HTTPException(
            status_code=400,
            detail=f"The {label} credential address is not a valid provider base URL.",
        ) from error
    except ResponseTooLargeError as error:
        raise HTTPException(
            status_code=502,
            detail=f"The {label} voice catalog returned a response that is too large.",
        ) from error

    if not 200 <= status_code < 300:
        request = httpx.Request("GET", url)
        response = httpx.Response(status_code, request=request, content=content)
        raise httpx.HTTPStatusError(
            f"The {label} voice catalog returned status {status_code}.",
            request=request,
            response=response,
        )
    try:
        return json.loads(content)
    except (ValueError, UnicodeDecodeError) as error:
        raise HTTPException(
            status_code=502,
            detail=f"The {label} voice catalog returned an invalid response.",
        ) from error


async def _fetch_elevenlabs(path: str, api_base: str, api_key: str):
    root = _elevenlabs_root(_validated_catalog_base(api_base, "ElevenLabs"))
    url = f"{root}{path}"
    await _require_public_catalog_url(url, "ElevenLabs")
    return await _fetch_provider_json(url, {"xi-api-key": api_key}, "ElevenLabs")


def _parse_elevenlabs_voices(payload) -> list[VoiceInfo]:
    items = payload.get("voices") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return []

    voices: list[VoiceInfo] = []
    for item in items:
        if not isinstance(item, dict):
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


def _parse_elevenlabs_languages(payload, model: str) -> list[LanguageInfo] | None:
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


voice_catalog_service = VoiceCatalogService()
