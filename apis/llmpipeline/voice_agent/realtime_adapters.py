"""Build the LiveKit realtime model for one voice session.

Realtime voice runs through LiveKit's provider plugins rather than LiteLLM, so
this module is the single mapping from a resolved realtime setting to an
executable plugin. Credentials come from the same resolver the pipeline uses,
which keeps BYOK, vault lookups, and platform keys consistent across engines.
An unknown provider is rejected before any provider client is constructed.
"""

from __future__ import annotations

import os

from google.genai import types as google_types
from livekit.agents import llm
from livekit.plugins import google, openai
from openai.types.beta.realtime.session import TurnDetection

from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import (
    CredentialResolution,
    is_byok,
    resolve_credentials,
)

from .contracts import (
    ERROR_CODE_CREDENTIALS_UNAVAILABLE,
    ERROR_CODE_INVALID_CONFIG,
    ERROR_CODE_UNSUPPORTED_PROVIDER,
)
from .events import configuration_error_code

TURN_DETECTION_ENV = "VOICE_REALTIME_TURN_DETECTION"
THINKING_BUDGET_ENV = "VOICE_REALTIME_THINKING_BUDGET"
# IMPORTANT NOTE: unset env resolves to SERVER_300; DEFAULT only means explicit
# "default" or the safe fallback for an invalid value.
TURN_DETECTION_DEFAULT = "default"
TURN_DETECTION_SEMANTIC_HIGH = "semantic_high"
TURN_DETECTION_SERVER_300 = "server_300"
_TURN_DETECTION_PROFILES = {
    TURN_DETECTION_DEFAULT,
    TURN_DETECTION_SEMANTIC_HIGH,
    TURN_DETECTION_SERVER_300,
}
TUNED_SILENCE_MS = 300
TUNED_PREFIX_PADDING_MS = 300

# IMPORTANT NOTE: this allowlist mirrors `VoiceAgentGraphHelpers.AllowedRealtimeProviders`
# in WorkspaceAPIs and `EXECUTABLE_REALTIME_PROVIDERS` in Studio. A provider that
# passes publish but is missing here fails the call after dispatch, so all three
# lists must change together.
_PROVIDER_ALIASES = {
    "openai": "openai",
    "azure": "azure",
    "gemini": "gemini",
    "googlegemini": "gemini",
    "google": "gemini",
    "google_gemini": "gemini",
    "googleai": "gemini",
}

# IMPORTANT NOTE: tenant model lists store LiteLLM model IDs (`gemini/...`,
# `openai/...`) while the realtime plugins call the provider APIs directly and
# reject unknown model names.
_MODEL_PREFIXES = {
    "openai": ("openai/",),
    "azure": ("azure/",),
    "gemini": ("gemini/",),
}


# IMPORTANT NOTE: Studio stores bare ISO 639-1 language codes ("en") while the Gemini
# Live API rejects them ("Unsupported language code 'en'") and accepts only BCP-47
# codes with a region ("en-US").
_GEMINI_LANGUAGE_CODES = {
    "ar": "ar-XA",
    "de": "de-DE",
    "en": "en-US",
    "es": "es-US",
    "fr": "fr-FR",
    "hi": "hi-IN",
    "id": "id-ID",
    "it": "it-IT",
    "ja": "ja-JP",
    "ko": "ko-KR",
    "nl": "nl-NL",
    "pl": "pl-PL",
    "pt": "pt-BR",
    "tr": "tr-TR",
}


class RealtimeConfigurationError(Exception):
    """A realtime provider cannot be executed; no provider call is made."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def normalize_realtime_provider(value: str | None) -> str:
    """Return the executable provider name, or an empty string when unknown."""

    return _PROVIDER_ALIASES.get((value or "").strip().lower(), "")


def normalize_realtime_model(provider: str, value: str | None) -> str:
    """Return the provider model ID without the LiteLLM routing prefix."""

    model = (value or "").strip()
    for prefix in _MODEL_PREFIXES.get(provider, ()):
        if model.lower().startswith(prefix):
            return model[len(prefix) :]
    return model


def build_realtime_model(agent_settings: dict, user: User) -> llm.RealtimeModel:
    """Build the provider plugin for the resolved realtime settings."""

    realtime_settings = agent_settings.get("realtime") or {}
    provider = normalize_realtime_provider(realtime_settings.get("provider"))
    model = normalize_realtime_model(provider, realtime_settings.get("model"))

    if not provider:
        raise RealtimeConfigurationError(
            f"Realtime voice provider '{realtime_settings.get('provider') or ''}' is not supported.",
            code=ERROR_CODE_UNSUPPORTED_PROVIDER,
        )

    code = configuration_error_code(provider=provider, model=model)
    if code is not None:
        raise RealtimeConfigurationError(
            "Realtime voice provider and model are required.",
            code=code,
        )

    # IMPORTANT NOTE: realtime is BYOK-only (see VoiceAgentGraphHelpers.ValidateRealtimeEngine);
    # a blank credential must fail closed instead of falling back to the platform key.
    if not is_byok(realtime_settings.get("credentialName")):
        raise RealtimeConfigurationError(
            "Realtime voice requires a BYOK credential.",
            code=ERROR_CODE_CREDENTIALS_UNAVAILABLE,
        )

    profile = turn_detection_profile()
    logger.info(
        "[voice-agent] realtime turn detection provider=%s profile=%s",
        provider,
        profile,
    )

    credentials = _resolve_credentials(provider, realtime_settings, user)
    voice_settings = agent_settings.get("ttsVoice") or {}
    voice = voice_settings.get("voice") or None
    language = voice_settings.get("language") or None
    speed = voice_settings.get("speed")

    logger.info(
        "[voice-agent] realtime model provider=%s model=%s voice=%s language=%s speed=%s",
        provider,
        model,
        voice,
        language,
        speed,
    )

    if provider == "openai":
        return _openai_model(model, voice, speed, credentials, profile)
    if provider == "azure":
        return _azure_model(model, voice, speed, credentials, profile)
    # IMPORTANT NOTE: Gemini Live exposes voice and language but no speech-speed
    # option, so ttsVoice.speed applies only to the OpenAI and Azure realtime models.
    return _gemini_model(model, voice, language, credentials, profile)


def turn_detection_profile(value: str | None = None) -> str:
    """Return the provider turn-detection profile selected for this deployment."""

    raw = (value if value is not None else os.getenv(TURN_DETECTION_ENV)) or ""
    profile = raw.strip().lower()
    if not profile:
        return TURN_DETECTION_SERVER_300
    if profile in _TURN_DETECTION_PROFILES:
        return profile
    logger.warning(
        "[voice-agent] ignoring invalid %s=%r; using %s",
        TURN_DETECTION_ENV,
        raw,
        TURN_DETECTION_DEFAULT,
    )
    return TURN_DETECTION_DEFAULT


def gemini_thinking_budget(value: str | None = None) -> int | None:
    """Return the configured Gemini thinking budget, or ``None`` when unset."""

    raw = (value if value is not None else os.getenv(THINKING_BUDGET_ENV)) or ""
    if not raw.strip():
        return None
    try:
        budget = int(raw.strip())
    except ValueError:
        logger.warning(
            "[voice-agent] ignoring invalid %s=%r", THINKING_BUDGET_ENV, raw
        )
        return None
    if budget < 0:
        logger.warning("[voice-agent] ignoring negative %s=%r", THINKING_BUDGET_ENV, raw)
        return None
    return budget


def _openai_turn_detection(profile: str) -> TurnDetection | None:
    if profile == TURN_DETECTION_SEMANTIC_HIGH:
        return TurnDetection(
            type="semantic_vad",
            eagerness="high",
            create_response=True,
            interrupt_response=True,
        )
    if profile == TURN_DETECTION_SERVER_300:
        return TurnDetection(
            type="server_vad",
            threshold=0.5,
            prefix_padding_ms=TUNED_PREFIX_PADDING_MS,
            silence_duration_ms=TUNED_SILENCE_MS,
            create_response=True,
            interrupt_response=True,
        )
    return None


def _gemini_input_config(profile: str) -> google_types.RealtimeInputConfig | None:
    if profile == TURN_DETECTION_DEFAULT:
        return None
    return google_types.RealtimeInputConfig(
        automatic_activity_detection=google_types.AutomaticActivityDetection(
            silence_duration_ms=TUNED_SILENCE_MS,
            prefix_padding_ms=TUNED_PREFIX_PADDING_MS,
            start_of_speech_sensitivity=(
                google_types.StartSensitivity.START_SENSITIVITY_HIGH
            ),
            end_of_speech_sensitivity=(
                google_types.EndSensitivity.END_SENSITIVITY_HIGH
            ),
        )
    )


def _resolve_credentials(
    provider: str,
    realtime_settings: dict,
    user: User,
) -> CredentialResolution:
    try:
        credentials = resolve_credentials(
            provider,
            realtime_settings.get("credentialName") or None,
            user,
        )
    except Exception as error:
        raise RealtimeConfigurationError(
            "The realtime credential could not be resolved.",
            code=ERROR_CODE_CREDENTIALS_UNAVAILABLE,
        ) from error

    if not credentials.kwargs.get("api_key"):
        raise RealtimeConfigurationError(
            "Realtime voice requires a provider API key.",
            code=ERROR_CODE_CREDENTIALS_UNAVAILABLE,
        )
    return credentials


def _openai_model(
    model: str,
    voice: str | None,
    speed: float | None,
    credentials: CredentialResolution,
    profile: str,
) -> llm.RealtimeModel:
    options = _connection_options(credentials)
    if voice:
        options["voice"] = voice
    if speed is not None:
        options["speed"] = speed
    turn_detection = _openai_turn_detection(profile)
    if turn_detection is not None:
        options["turn_detection"] = turn_detection
    return openai.realtime.RealtimeModel(model=model, **options)


def _azure_model(
    model: str,
    voice: str | None,
    speed: float | None,
    credentials: CredentialResolution,
    profile: str,
) -> llm.RealtimeModel:
    if not credentials.kwargs.get("api_base"):
        raise RealtimeConfigurationError(
            "Realtime voice requires an Azure endpoint.",
            code=ERROR_CODE_CREDENTIALS_UNAVAILABLE,
        )

    options = _connection_options(credentials)
    if voice:
        options["voice"] = voice
    if speed is not None:
        options["speed"] = speed
    if credentials.kwargs.get("api_version"):
        options["api_version"] = credentials.kwargs["api_version"]
    # IMPORTANT NOTE: Azure keeps the plugin's 200 ms server VAD; the beta
    # protocol rejects the semantic option that OpenAI accepts.
    if profile != TURN_DETECTION_DEFAULT:
        logger.info(
            "[voice-agent] turn detection profile %s does not apply to Azure;"
            " keeping the plugin default",
            profile,
        )
    return openai.realtime.RealtimeModel.with_azure(azure_deployment=model, **options)


def _gemini_model(
    model: str,
    voice: str | None,
    language: str | None,
    credentials: CredentialResolution,
    profile: str,
) -> llm.RealtimeModel:
    options = {"api_key": credentials.kwargs["api_key"], "api_version": "v1beta"}
    # IMPORTANT NOTE: google-genai defaults the Live API to a version that
    # returns 404 for every Live model; v1beta is the version that serves them.
    if credentials.kwargs.get("api_version"):
        options["api_version"] = credentials.kwargs["api_version"]
    if voice:
        # IMPORTANT NOTE: the Live API matches prebuilt voice names case-sensitively
        # ("Puck", "Kore"), while the Studio voice list stores them lowercase.
        voice = voice.strip()
        options["voice"] = voice[:1].upper() + voice[1:]
    if language:
        options["language"] = _gemini_language_code(language)
    input_config = _gemini_input_config(profile)
    if input_config is not None:
        options["realtime_input_config"] = input_config
    thinking_budget = gemini_thinking_budget()
    if thinking_budget is not None:
        options["thinking_config"] = google_types.ThinkingConfig(
            thinking_budget=thinking_budget
        )
    return google.beta.realtime.RealtimeModel(model=model, **options)


def _gemini_language_code(language: str) -> str:
    language = language.strip()
    return _GEMINI_LANGUAGE_CODES.get(language.lower(), language)


def _connection_options(credentials: CredentialResolution) -> dict:
    options = {"api_key": credentials.kwargs["api_key"]}
    if credentials.kwargs.get("api_base"):
        options["base_url"] = credentials.kwargs["api_base"]
    return options
