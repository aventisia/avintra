"""Static voice tables for providers that publish no voice list endpoint.

OpenAI and Azure voices and languages are provider-defined constants, keyed by
model and capability. ElevenLabs and Gemini are listed live by their adapters;
Gemini also takes its speech voice ids and language names from here.
"""
from __future__ import annotations

from .schemas import LanguageInfo, VoiceCapability, VoiceInfo

# IMPORTANT NOTE: keep in sync with the executable voice providers in
# `voice_agent/realtime_adapters.py`, `VoiceAgentGraphHelpers` in WorkspaceAPIs,
# and `EXECUTABLE_REALTIME_PROVIDERS` in Studio.
PROVIDERS_BY_CAPABILITY: dict[VoiceCapability, tuple[str, ...]] = {
    "tts": ("openai", "azure", "elevenlabs", "gemini"),
    "realtime": ("openai", "azure", "gemini"),
}

_OPENAI_VOICES: tuple[tuple[str, str], ...] = (
    ("alloy", "Alloy"),
    ("ash", "Ash"),
    ("ballad", "Ballad"),
    ("coral", "Coral"),
    ("echo", "Echo"),
    ("fable", "Fable"),
    ("onyx", "Onyx"),
    ("nova", "Nova"),
    ("sage", "Sage"),
    ("shimmer", "Shimmer"),
    ("verse", "Verse"),
    ("marin", "Marin"),
    ("cedar", "Cedar"),
)

# IMPORTANT NOTE: the Realtime API does not accept the Fable, Onyx, or Nova
# voices that the TTS endpoint supports.
_OPENAI_REALTIME_VOICES: tuple[tuple[str, str], ...] = tuple(
    entry for entry in _OPENAI_VOICES if entry[0] not in {"fable", "onyx", "nova"}
)

# IMPORTANT NOTE: the tts-1 models reject the newer voices.
_OPENAI_TTS_1_VOICES: tuple[tuple[str, str], ...] = tuple(
    entry for entry in _OPENAI_VOICES if entry[0] not in {"ballad", "verse", "marin", "cedar"}
)

# IMPORTANT NOTE: every Gemini speech model accepts these voices in any of its
# languages, although the Voices API tags each of them `en-US` only.
GEMINI_SPEECH_VOICE_IDS = frozenset(
    (
        "zephyr puck charon kore fenrir leda orus aoede callirrhoe autonoe enceladus "
        "iapetus umbriel algieba despina erinome algenib rasalgethi laomedeia achernar "
        "alnilam schedar gacrux pulcherrima achird zubenelgenubi vindemiatrix sadachbia "
        "sadaltager sulafat"
    ).split()
)

_OPENAI_TTS_LANGUAGES: tuple[tuple[str, str], ...] = (
    ("af", "Afrikaans"),
    ("ar", "Arabic"),
    ("hy", "Armenian"),
    ("az", "Azerbaijani"),
    ("be", "Belarusian"),
    ("bs", "Bosnian"),
    ("bg", "Bulgarian"),
    ("ca", "Catalan"),
    ("zh", "Chinese"),
    ("hr", "Croatian"),
    ("cs", "Czech"),
    ("da", "Danish"),
    ("nl", "Dutch"),
    ("en", "English"),
    ("et", "Estonian"),
    ("fi", "Finnish"),
    ("fr", "French"),
    ("gl", "Galician"),
    ("de", "German"),
    ("el", "Greek"),
    ("he", "Hebrew"),
    ("hi", "Hindi"),
    ("hu", "Hungarian"),
    ("is", "Icelandic"),
    ("id", "Indonesian"),
    ("it", "Italian"),
    ("ja", "Japanese"),
    ("kn", "Kannada"),
    ("kk", "Kazakh"),
    ("ko", "Korean"),
    ("lv", "Latvian"),
    ("lt", "Lithuanian"),
    ("mk", "Macedonian"),
    ("ms", "Malay"),
    ("mr", "Marathi"),
    ("mi", "Maori"),
    ("ne", "Nepali"),
    ("no", "Norwegian"),
    ("fa", "Persian"),
    ("pl", "Polish"),
    ("pt", "Portuguese"),
    ("ro", "Romanian"),
    ("ru", "Russian"),
    ("sr", "Serbian"),
    ("sk", "Slovak"),
    ("sl", "Slovenian"),
    ("es", "Spanish"),
    ("sw", "Swahili"),
    ("sv", "Swedish"),
    ("tl", "Tagalog"),
    ("ta", "Tamil"),
    ("th", "Thai"),
    ("tr", "Turkish"),
    ("uk", "Ukrainian"),
    ("ur", "Urdu"),
    ("vi", "Vietnamese"),
    ("cy", "Welsh"),
)

_LANGUAGE_NAMES: dict[str, str] = dict(_OPENAI_TTS_LANGUAGES) | {
    "am": "Amharic",
    "bn": "Bengali",
    "fil": "Filipino",
    "gu": "Gujarati",
    "jv": "Javanese",
    "ml": "Malayalam",
    "pa": "Punjabi",
    "te": "Telugu",
    "yue": "Cantonese",
}

_ENGLISH_ONLY: tuple[tuple[str, str], ...] = (("en", "English"),)


def _voices(entries: tuple[tuple[str, str], ...]) -> list[VoiceInfo]:
    return [VoiceInfo(id=voice_id, name=name) for voice_id, name in entries]


def _languages(entries: tuple[tuple[str, str], ...]) -> list[LanguageInfo]:
    return [LanguageInfo(id=code, name=name) for code, name in entries]


def static_voices(provider: str, model: str, capability: VoiceCapability) -> list[VoiceInfo]:
    """Return the voices an OpenAI or Azure model offers."""
    if provider not in {"openai", "azure"}:
        return []
    if capability == "realtime":
        return _voices(_OPENAI_REALTIME_VOICES)
    if model.split("/")[-1].lower().startswith("tts-1"):
        return _voices(_OPENAI_TTS_1_VOICES)
    return _voices(_OPENAI_VOICES)


def static_languages(provider: str, capability: VoiceCapability) -> list[LanguageInfo]:
    """Return the languages an OpenAI or Azure voice model supports."""
    if provider not in {"openai", "azure"}:
        return []
    return _languages(_OPENAI_TTS_LANGUAGES if capability == "tts" else _ENGLISH_ONLY)


def language_name(code: str) -> str:
    """Return the English name of a language code, or the code itself."""
    return _LANGUAGE_NAMES.get(code, code)
