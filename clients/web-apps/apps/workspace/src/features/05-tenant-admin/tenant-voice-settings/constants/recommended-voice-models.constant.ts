import { ModelCapabilityEnum, ModelProviderEnum } from "@avplatform/ui/enums";

/** A speech model the web app recommends for Home chat voice, pinned on the Voice page. */
export type RecommendedVoiceModel = {
  /** The voice feature the model can serve. */
  capability: ModelCapabilityEnum.Stt | ModelCapabilityEnum.Tts;

  /** The provider that serves the model. */
  providerType: ModelProviderEnum;

  /** The canonical model identifier. */
  modelId: string;
};

/** The fixed list of speech models that carry the Recommended badge. */
export const RECOMMENDED_VOICE_MODELS: readonly RecommendedVoiceModel[] = [
  {
    capability: ModelCapabilityEnum.Stt,
    providerType: ModelProviderEnum.OpenAI,
    modelId: "gpt-4o-mini-transcribe",
  },
  {
    capability: ModelCapabilityEnum.Stt,
    providerType: ModelProviderEnum.ElevenLabs,
    modelId: "scribe_v2",
  },
  {
    capability: ModelCapabilityEnum.Tts,
    providerType: ModelProviderEnum.OpenAI,
    modelId: "gpt-4o-mini-tts",
  },
  {
    capability: ModelCapabilityEnum.Tts,
    providerType: ModelProviderEnum.ElevenLabs,
    modelId: "eleven_multilingual_v2",
  },
];
