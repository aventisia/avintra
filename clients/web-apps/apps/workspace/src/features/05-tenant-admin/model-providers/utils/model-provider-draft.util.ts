import { toModelCapability } from "@avplatform/ui/utils/model-capability.util";

import { EnabledModelDto } from "../dtos/enabled-model.dto";
import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";
import { TenantModelProviderDto } from "../dtos/model-provider-dto";
import { canonicalizeEnabledModels, canonicalizeModelIds } from "./model-id.util";

export type ProviderDraft = {
  credentialName: string;
  enabledModelIds: string[];
  enabledModels: EnabledModelDto[];
  isDisabled: boolean;
};

/** Starts a draft from the stored configuration; a provider not set up yet starts empty. */
export const buildProviderDraft = (
  providerValue: string,
  config?: TenantModelProviderDto,
): ProviderDraft => ({
  credentialName: config?.credentialName ?? config?.credentialId ?? "",
  enabledModelIds: canonicalizeModelIds(providerValue, config?.enabledModelIds ?? []),
  enabledModels: canonicalizeEnabledModels(providerValue, config?.enabledModels ?? []),
  isDisabled: Boolean(config?.isDisabled),
});

/** True when the draft differs from the saved one in credential, disabled state, or enabled models. */
export const isProviderDraftDirty = (saved: ProviderDraft, draft: ProviderDraft) => {
  if (saved.credentialName !== draft.credentialName) return true;
  if (saved.isDisabled !== draft.isDisabled) return true;
  if (saved.enabledModelIds.length !== draft.enabledModelIds.length) return true;
  const savedIds = new Set(saved.enabledModelIds);
  return draft.enabledModelIds.some((id) => !savedIds.has(id));
};

type BuildProviderSavePayloadInput = {
  providerType: TenantModelProviderDto["providerType"];
  config?: TenantModelProviderDto;
  draft: ProviderDraft;
  providerModels: LlmModelInfoDto[];
};

/**
 * Builds the save payload from the draft, or null when there is no credential to save with.
 * IMPORTANT NOTE: when no credential was chosen, the stored credential name is used so a disabled
 * provider whose stored credential is a GUID that matches no option can still be re-enabled.
 */
export const buildProviderSavePayload = ({
  providerType,
  config,
  draft,
  providerModels,
}: BuildProviderSavePayloadInput): TenantModelProviderDto | null => {
  const credentialName = draft.credentialName || config?.credentialName || "";
  const credentialId = config?.credentialId ?? null;
  if (!credentialName && !credentialId) return null;

  const enabledModels = draft.enabledModelIds.map((modelId): EnabledModelDto => {
    const storedCapability = draft.enabledModels.find((m) => m.modelId === modelId)?.capability;
    const catalogCapability = providerModels.find((m) => m.id === modelId)?.capability;
    return { modelId, capability: storedCapability ?? toModelCapability(catalogCapability) };
  });

  return {
    providerType,
    credentialName,
    credentialId,
    enabledModelIds: draft.enabledModelIds,
    enabledModels,
    isDisabled: draft.isDisabled,
  };
};
