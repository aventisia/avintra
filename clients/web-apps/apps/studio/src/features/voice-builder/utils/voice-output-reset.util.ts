import type { VoiceOption } from "@/features/dynamic-config-panel";
import { getVoiceClearedNote } from "@/features/dynamic-config-panel/utils/voice-reset-note.util";

export type VoiceOutputSelection = {
  provider?: string;
  language?: string;
  model?: string;
  credential?: string;
  voice?: string;
};

export type VoiceOutputReset = {
  clearLanguage: boolean;
  clearVoice: boolean;
  note: string | null;
};

const NO_VOICE_OUTPUT_RESET: VoiceOutputReset = {
  clearLanguage: false,
  clearVoice: false,
  note: null,
};

/** What a provider, language, model, or credential change clears in the voice pickers. */
export const getVoiceOutputReset = (
  previous: VoiceOutputSelection,
  current: VoiceOutputSelection,
  voices: VoiceOption[],
): VoiceOutputReset => {
  const providerChanged = previous.provider !== current.provider;
  const languageChanged = previous.language !== current.language;
  const modelChanged = previous.model !== current.model;
  const credentialChanged = previous.credential !== current.credential;

  if (providerChanged) {
    return {
      clearLanguage: true,
      clearVoice: true,
      note: getVoiceClearedNote({
        providerChanged: true,
        languageChanged: false,
        language: current.language,
        voice: current.voice,
      }),
    };
  }

  if (languageChanged) {
    return {
      clearLanguage: false,
      clearVoice: true,
      note: getVoiceClearedNote({
        providerChanged: false,
        languageChanged: true,
        voice: current.voice,
      }),
    };
  }

  if (!modelChanged && !credentialChanged) return NO_VOICE_OUTPUT_RESET;

  const isVoiceOffered = !current.voice || voices.some((option) => option.value === current.voice);
  if (isVoiceOffered) return NO_VOICE_OUTPUT_RESET;

  return {
    clearLanguage: false,
    clearVoice: true,
    note: getVoiceClearedNote({
      providerChanged: false,
      languageChanged: false,
      modelChanged,
      credentialChanged,
      voice: current.voice,
    }),
  };
};
