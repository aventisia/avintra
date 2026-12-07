import { ModelCapabilityEnum, ModelProviderEnum } from "@avplatform/ui/enums";
import { describe, expect, it } from "vitest";

import { TenantModelProviderDto } from "../../dtos/model-provider-dto";
import {
  buildProviderDraft,
  buildProviderSavePayload,
  isProviderDraftDirty,
} from "../model-provider-draft.util";

const config: TenantModelProviderDto = {
  id: "row-1",
  providerType: ModelProviderEnum.OpenAI,
  credentialId: "credential-id",
  credentialName: "team-key",
  enabledModelIds: ["gpt-a", "gpt-b"],
  enabledModels: [{ modelId: "gpt-a", capability: ModelCapabilityEnum.Text }],
  isDisabled: false,
};

describe("buildProviderDraft", () => {
  it("starts empty for a provider that is not set up", () => {
    expect(buildProviderDraft("OpenAI")).toEqual({
      credentialName: "",
      enabledModelIds: [],
      enabledModels: [],
      isDisabled: false,
    });
  });

  it("reads the stored credential, models and disabled state", () => {
    const draft = buildProviderDraft("OpenAI", { ...config, isDisabled: true });
    expect(draft.credentialName).toBe("team-key");
    expect(draft.enabledModelIds).toEqual(["gpt-a", "gpt-b"]);
    expect(draft.isDisabled).toBe(true);
  });

  it("falls back to the credential id when there is no credential name", () => {
    expect(buildProviderDraft("OpenAI", { ...config, credentialName: null }).credentialName).toBe(
      "credential-id",
    );
  });
});

describe("isProviderDraftDirty", () => {
  const saved = buildProviderDraft("OpenAI", config);

  it("is false for an identical draft, whatever the model order", () => {
    expect(isProviderDraftDirty(saved, { ...saved, enabledModelIds: ["gpt-b", "gpt-a"] })).toBe(
      false,
    );
  });

  it("is true when a model, the credential, or the disabled state changes", () => {
    expect(isProviderDraftDirty(saved, { ...saved, enabledModelIds: ["gpt-a"] })).toBe(true);
    expect(isProviderDraftDirty(saved, { ...saved, enabledModelIds: ["gpt-a", "gpt-c"] })).toBe(
      true,
    );
    expect(isProviderDraftDirty(saved, { ...saved, credentialName: "other" })).toBe(true);
    expect(isProviderDraftDirty(saved, { ...saved, isDisabled: true })).toBe(true);
  });
});

describe("buildProviderSavePayload", () => {
  const providerType = ModelProviderEnum.OpenAI;

  it("returns null when there is no credential to save with", () => {
    const draft = buildProviderDraft("OpenAI");
    expect(buildProviderSavePayload({ providerType, draft, providerModels: [] })).toBeNull();
  });

  it("keeps the stored credential when none was re-selected", () => {
    const draft = { ...buildProviderDraft("OpenAI", config), credentialName: "" };
    const payload = buildProviderSavePayload({ providerType, config, draft, providerModels: [] });
    expect(payload?.credentialName).toBe("team-key");
    expect(payload?.credentialId).toBe("credential-id");
  });

  it("keeps stored capabilities and takes the rest from the catalog", () => {
    const draft = buildProviderDraft("OpenAI", config);
    const payload = buildProviderSavePayload({
      providerType,
      config,
      draft,
      providerModels: [{ id: "gpt-b", capability: "text" }],
    });
    expect(payload?.enabledModelIds).toEqual(["gpt-a", "gpt-b"]);
    expect(payload?.enabledModels).toHaveLength(2);
    expect(payload?.enabledModels?.[0]).toEqual({
      modelId: "gpt-a",
      capability: ModelCapabilityEnum.Text,
    });
  });
});
