import { ModelCapabilityEnum, ModelProviderEnum } from "@avplatform/ui/enums";
import { describe, expect, it } from "vitest";

import { TenantModelProviderDto } from "../../dtos/model-provider-dto";
import { buildProviderDisabledPayload, withProviderDisabled } from "../model-provider-payload.util";

const config: TenantModelProviderDto = {
  id: "row-1",
  providerType: ModelProviderEnum.OpenAI,
  credentialId: "legacy-credential-id",
  credentialName: "shared-key",
  isLegacyCredential: true,
  providerUrl: null,
  enabledModelIds: ["gpt-a", "gpt-b"],
  enabledModels: [
    { modelId: "gpt-a", capability: ModelCapabilityEnum.Text },
    { modelId: "gpt-b", capability: null },
  ],
  isDisabled: false,
};

describe("buildProviderDisabledPayload", () => {
  it("flips isDisabled and keeps the stored credential id and models", () => {
    const payload = buildProviderDisabledPayload(config, true);
    expect(payload).toEqual({
      id: "row-1",
      providerType: config.providerType,
      credentialId: "legacy-credential-id",
      providerUrl: null,
      enabledModelIds: ["gpt-a", "gpt-b"],
      enabledModels: config.enabledModels,
      isDisabled: true,
    });
  });

  it("never sends the credential name", () => {
    expect(buildProviderDisabledPayload(config, true)).not.toHaveProperty("credentialName");
  });

  it("leaves an empty enabled-model list out so the server rebuilds it from the ids", () => {
    const payload = buildProviderDisabledPayload({ ...config, enabledModels: [] }, true);
    expect(payload.enabledModels).toBeUndefined();
    expect(payload.enabledModelIds).toEqual(["gpt-a", "gpt-b"]);
  });
});

describe("withProviderDisabled", () => {
  it("changes only the named provider, so rolling one back leaves the others alone", () => {
    const other = { ...config, id: "row-2", providerType: ModelProviderEnum.Anthropic };
    const flipped = withProviderDisabled([config, other], ModelProviderEnum.OpenAI, true);
    expect(flipped.map((p) => p.isDisabled)).toEqual([true, false]);
    const restored = withProviderDisabled(flipped, ModelProviderEnum.OpenAI, false);
    expect(restored.map((p) => p.isDisabled)).toEqual([false, false]);
  });
});
