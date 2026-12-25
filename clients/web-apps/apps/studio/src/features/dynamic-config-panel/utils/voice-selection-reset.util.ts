import type { VoiceOption } from "../types/voice-provider.type";
import { getVoiceClearedNote, getVoiceUnavailableNote } from "./voice-reset-note.util";

export type VoiceSelection = {
  provider: string;
  model: string;
  credential: string;
  language: string;
  voice: string;
};

export type VoiceSelectionReset = {
  clearLanguage: boolean;
  clearVoice: boolean;
  note: string | null;
};

/** What a provider, credential, or language change clears immediately. */
export const getVoiceSelectionReset = (
  previous: Pick<VoiceSelection, "provider" | "credential" | "language" | "voice">,
  current: Pick<VoiceSelection, "provider" | "credential" | "language" | "voice">,
): VoiceSelectionReset => {
  if (previous.provider !== current.provider) {
    return {
      clearLanguage: true,
      clearVoice: true,
      note: getVoiceClearedNote({
        providerChanged: true,
        languageChanged: false,
        language: current.language || undefined,
        voice: current.voice || undefined,
      }),
    };
  }

  if (previous.credential !== current.credential) {
    return {
      clearLanguage: true,
      clearVoice: true,
      note: getVoiceClearedNote({
        providerChanged: false,
        languageChanged: false,
        credentialChanged: true,
        language: current.language || undefined,
        voice: current.voice || undefined,
      }),
    };
  }

  if (previous.language !== current.language) {
    return {
      clearLanguage: false,
      clearVoice: true,
      note: getVoiceClearedNote({
        providerChanged: false,
        languageChanged: true,
        voice: current.voice || undefined,
      }),
    };
  }

  return { clearLanguage: false, clearVoice: false, note: null };
};

/** Names the language/voice a loaded languages catalog no longer offers. */
export const getVoiceModelUnavailableNote = (
  validationReason: "initial" | "model",
  language: string,
  voice: string,
): string | null => {
  if (validationReason === "model") {
    return getVoiceClearedNote({
      providerChanged: false,
      languageChanged: false,
      modelChanged: true,
      language: language || undefined,
      voice: voice || undefined,
    });
  }
  return getVoiceUnavailableNote({
    scope: "model",
    languageCleared: Boolean(language),
    voiceCleared: Boolean(voice),
  });
};

/** Names the voice a loaded voices catalog no longer offers for the language. */
export const getVoiceLanguageUnavailableNote = (
  validationReason: "initial" | "model",
  voice: string,
): string | null => {
  if (!voice) return null;
  if (validationReason === "model") {
    return getVoiceClearedNote({
      providerChanged: false,
      languageChanged: false,
      modelChanged: true,
      voice,
    });
  }
  return getVoiceUnavailableNote({
    scope: "language",
    languageCleared: false,
    voiceCleared: true,
  });
};

/** Returns the offered provider language ID for a saved value. */
export const findOfferedLanguage = (
  options: Pick<VoiceOption, "value">[],
  value: string,
): string | null => options.find((option) => option.value === value)?.value ?? null;

/** Returns the offered provider voice ID for a saved value. */
export const findOfferedVoice = (
  options: Pick<VoiceOption, "value">[],
  value: string,
): string | null => options.find((option) => option.value === value)?.value ?? null;
