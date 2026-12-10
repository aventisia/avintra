import { ModelCapabilityEnum, ModelProviderEnum } from "@avplatform/ui/enums";

import { TenantEnabledModelDto } from "../dtos/tenant-enabled-model.dto";

/** The Realtime hint when the tenant's enabled voice models are ElevenLabs only, or null for the generic hint. */
export const getElevenLabsRealtimeHint = (models: TenantEnabledModelDto[]): string | null =>
  models.some(
    (model) =>
      model.providerType === ModelProviderEnum.ElevenLabs &&
      (model.capability === ModelCapabilityEnum.Stt ||
        model.capability === ModelCapabilityEnum.Tts),
  )
    ? "ElevenLabs isn't available for realtime voice. Its models are speech-to-text and text-to-speech, so pick them in Pipeline mode."
    : null;
