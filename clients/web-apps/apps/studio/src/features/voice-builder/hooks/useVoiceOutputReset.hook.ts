import { useEffect, useRef, useState } from "react";
import { useFormContext } from "react-hook-form";

import { type VoiceProviderData } from "@/features/dynamic-config-panel";

import { VOICE_OUTPUT_FIELDS } from "../constants/voice-builder.constant";
import type { VoiceEngineMode } from "../types/voice-builder.type";
import { type VoiceOutputSelection, getVoiceOutputReset } from "../utils/voice-output-reset.util";

type VoiceOutputResetOptions = {
  mode: VoiceEngineMode;
  provider?: string;
  model?: string;
  language?: string;
  credential?: string;
  voice?: string;
  providerData: VoiceProviderData;
  isCatalogReady: boolean;
};

/** Clears a saved voice when the provider, language, model, or credential it belongs to changes, and names what it cleared. */
export const useVoiceOutputReset = ({
  mode,
  provider,
  model,
  language,
  credential,
  voice,
  providerData,
  isCatalogReady,
}: VoiceOutputResetOptions) => {
  const { setValue, formState } = useFormContext();
  const fields = VOICE_OUTPUT_FIELDS[mode];
  const previous = useRef<VoiceOutputSelection>({});
  const [clearedNote, setClearedNote] = useState<string | null>(null);

  useEffect(() => {
    if (formState.disabled || !provider || !isCatalogReady) return;

    const current: VoiceOutputSelection = { provider, model, language, credential, voice };
    const previousSelection = previous.current;
    const isFirstRun = previousSelection.provider === undefined;
    const voiceChanged = previousSelection.voice !== voice;
    previous.current = { ...current };

    if (isFirstRun) {
      const languageIsKnown =
        !language || providerData.languages.some((option) => option.value === language);
      if (!languageIsKnown) {
        setValue(fields.language, "", { shouldDirty: false });
        setValue(fields.voice, "", { shouldDirty: false });
      } else if (voice && !providerData.voices.some((option) => option.value === voice)) {
        setValue(fields.voice, "", { shouldDirty: false });
      }
      return;
    }

    const reset = getVoiceOutputReset(previousSelection, current, providerData.voices);

    if (reset.clearLanguage) {
      setValue(fields.language, "", { shouldDirty: true });
      previous.current.language = "";
    }
    if (reset.clearVoice) {
      setValue(fields.voice, "", { shouldDirty: true });
      previous.current.voice = "";
    }

    if (reset.note) {
      setClearedNote(reset.note);
    } else if (voiceChanged && voice) {
      setClearedNote(null);
    }
  }, [
    provider,
    model,
    language,
    credential,
    voice,
    providerData,
    isCatalogReady,
    formState.disabled,
    setValue,
    fields,
  ]);

  return clearedNote;
};
