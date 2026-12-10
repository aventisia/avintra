import { ModelCapabilityEnum, ModelProviderEnum } from "@avplatform/ui/enums";
import { describe, expect, it } from "vitest";

import { TenantEnabledModelDto } from "../../dtos/tenant-enabled-model.dto";
import { getElevenLabsRealtimeHint } from "../elevenLabsRealtimeHint.util";

const model = (
  providerType: ModelProviderEnum,
  capability: ModelCapabilityEnum | null,
): TenantEnabledModelDto => ({ providerType, modelId: "model", capability });

const ELEVENLABS_HINT =
  "ElevenLabs isn't available for realtime voice. Its models are speech-to-text and text-to-speech, so pick them in Pipeline mode.";

describe("getElevenLabsRealtimeHint", () => {
  it("explains where ElevenLabs speech-to-text and text-to-speech models belong", () => {
    expect(
      getElevenLabsRealtimeHint([model(ModelProviderEnum.ElevenLabs, ModelCapabilityEnum.Stt)]),
    ).toBe(ELEVENLABS_HINT);
    expect(
      getElevenLabsRealtimeHint([model(ModelProviderEnum.ElevenLabs, ModelCapabilityEnum.Tts)]),
    ).toBe(ELEVENLABS_HINT);
  });

  it("keeps the generic hint for other capabilities and providers", () => {
    expect(
      getElevenLabsRealtimeHint([model(ModelProviderEnum.ElevenLabs, ModelCapabilityEnum.Text)]),
    ).toBeNull();
    expect(
      getElevenLabsRealtimeHint([
        model(ModelProviderEnum.ElevenLabs, ModelCapabilityEnum.Realtime),
      ]),
    ).toBeNull();
    expect(getElevenLabsRealtimeHint([model(ModelProviderEnum.ElevenLabs, null)])).toBeNull();
    expect(
      getElevenLabsRealtimeHint([model(ModelProviderEnum.OpenAI, ModelCapabilityEnum.Stt)]),
    ).toBeNull();
    expect(getElevenLabsRealtimeHint([])).toBeNull();
  });
});
