import { useFormContext, useWatch } from "react-hook-form";

import { isTtsPreviewSupported } from "../../utils/voice-preview.util";

export const PRONUNCIATION_TOGGLE_NAME = "__PronunciationEnabled__Voice";
export const PRONUNCIATION_FIELD_NAME = "__Pronunciation__Voice";

export const usePronunciationProviderNote = (): string | null => {
  const { control } = useFormContext();
  const [engineMode, ttsProvider] = useWatch({
    control,
    name: ["__EngineMode__Voice", "__ModelConfig__TextToSpeech.provider"],
  });

  if (engineMode === "realtime") {
    return "Realtime agents apply these terms through their spoken instructions.";
  }
  return ttsProvider && !isTtsPreviewSupported(ttsProvider as string)
    ? "This voice can't be previewed, but the terms still apply wherever it speaks."
    : null;
};
