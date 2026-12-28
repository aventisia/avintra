"""Static provider voice catalogs for providers without a live list API.

Only ElevenLabs exposes live model language and account voice endpoints (see
``service.py``). OpenAI, Azure and Gemini voices and languages are
provider-defined constants, so the catalog is keyed by provider and capability
while the selected model decides the supported languages.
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

_GEMINI_VOICES: tuple[tuple[str, str], ...] = (
    ("Zephyr", "Zephyr"),
    ("Puck", "Puck"),
    ("Charon", "Charon"),
    ("Kore", "Kore"),
    ("Fenrir", "Fenrir"),
    ("Leda", "Leda"),
    ("Orus", "Orus"),
    ("Aoede", "Aoede"),
    ("Callirrhoe", "Callirrhoe"),
    ("Autonoe", "Autonoe"),
    ("Enceladus", "Enceladus"),
    ("Iapetus", "Iapetus"),
    ("Umbriel", "Umbriel"),
    ("Algieba", "Algieba"),
    ("Despina", "Despina"),
    ("Erinome", "Erinome"),
    ("Algenib", "Algenib"),
    ("Rasalgethi", "Rasalgethi"),
    ("Laomedeia", "Laomedeia"),
    ("Achernar", "Achernar"),
    ("Alnilam", "Alnilam"),
    ("Schedar", "Schedar"),
    ("Gacrux", "Gacrux"),
    ("Pulcherrima", "Pulcherrima"),
    ("Achird", "Achird"),
    ("Zubenelgenubi", "Zubenelgenubi"),
    ("Vindemiatrix", "Vindemiatrix"),
    ("Sadachbia", "Sadachbia"),
    ("Sadaltager", "Sadaltager"),
    ("Sulafat", "Sulafat"),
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

_GEMINI_LANGUAGES: tuple[tuple[str, str], ...] = (
    ("ar", "Arabic"),
    ("bn", "Bengali"),
    ("zh", "Chinese (Mandarin)"),
    ("nl", "Dutch"),
    ("en", "English"),
    ("fr", "French"),
    ("de", "German"),
    ("el", "Greek"),
    ("gu", "Gujarati"),
    ("hi", "Hindi"),
    ("id", "Indonesian"),
    ("it", "Italian"),
    ("ja", "Japanese"),
    ("kn", "Kannada"),
    ("ko", "Korean"),
    ("ml", "Malayalam"),
    ("mr", "Marathi"),
    ("pl", "Polish"),
    ("pt", "Portuguese"),
    ("pa", "Punjabi"),
    ("ru", "Russian"),
    ("es", "Spanish"),
    ("sw", "Swahili"),
    ("ta", "Tamil"),
    ("te", "Telugu"),
    ("th", "Thai"),
    ("tr", "Turkish"),
    ("uk", "Ukrainian"),
    ("vi", "Vietnamese"),
    ("ur", "Urdu"),
)

_ENGLISH_ONLY: tuple[tuple[str, str], ...] = (("en", "English"),)


def _voices(entries: tuple[tuple[str, str], ...]) -> list[VoiceInfo]:
    return [VoiceInfo(id=voice_id, name=name) for voice_id, name in entries]


def _languages(entries: tuple[tuple[str, str], ...]) -> list[LanguageInfo]:
    return [LanguageInfo(id=code, name=name) for code, name in entries]


def static_voices(provider: str, capability: VoiceCapability) -> list[VoiceInfo]:
    """Return the provider's known voices without an external call."""

    if provider in {"openai", "azure"}:
        return _voices(
            _OPENAI_REALTIME_VOICES if capability == "realtime" else _OPENAI_VOICES
        )
    if provider == "gemini":
        # IMPORTANT NOTE: Studio stores Gemini voice names lowercase and the
        # runtime capitalizes them for the TTS and Live APIs.
        return [
            VoiceInfo(id=voice_id.lower(), name=name) for voice_id, name in _GEMINI_VOICES
        ]
    return []


def static_languages(
    provider: str,
    model: str,
    capability: VoiceCapability,
) -> list[LanguageInfo]:
    """Return the languages the provider/model supports without an external call."""

    if provider in {"openai", "azure"}:
        return _languages(
            _OPENAI_TTS_LANGUAGES if capability == "tts" else _ENGLISH_ONLY
        )
    if provider == "gemini":
        return _languages(_GEMINI_LANGUAGES)
    return []
