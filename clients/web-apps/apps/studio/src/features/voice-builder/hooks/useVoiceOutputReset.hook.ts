import { type VoiceOption, useVoiceSelectionReset } from "@/features/dynamic-config-panel";

import { VOICE_OUTPUT_FIELDS } from "../constants/voice-builder.constant";
import type { VoiceEngineMode } from "../types/voice-builder.type";

type VoiceOutputResetOptions = {
  mode: VoiceEngineMode;
  provider?: string;
  model?: string;
  language?: string;
  credential?: string;
  voice?: string;
  languages: VoiceOption[];
  voices: VoiceOption[];
  languagesReady: boolean;
  voicesReady: boolean;
  isDirty: boolean;
};

/** Applies the shared voice selection reset rules to the active engine's fields. */
export const useVoiceOutputReset = ({
  mode,
  provider,
  model,
  language,
  credential,
  voice,
  languages,
  voices,
  languagesReady,
  voicesReady,
  isDirty,
}: VoiceOutputResetOptions) =>
  useVoiceSelectionReset({
    fields: {
      language: VOICE_OUTPUT_FIELDS[mode].language,
      voice: VOICE_OUTPUT_FIELDS[mode].voice,
    },
    provider,
    model,
    credential,
    language,
    voice,
    languages,
    voices,
    languagesReady,
    voicesReady,
    isDirty,
  });
