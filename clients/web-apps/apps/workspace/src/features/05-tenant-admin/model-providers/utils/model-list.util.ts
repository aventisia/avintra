import {
  formatCapabilityLabel,
  toModelCapability,
} from "@avplatform/ui/utils/model-capability.util";

import { EnabledModelDto } from "../dtos/enabled-model.dto";
import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";

export type ModelView = "all" | "enabled";

/** Lists the models whose ids are in `pinnedIds` first and keeps the catalog order within each group. */
export const orderPinnedFirst = (models: LlmModelInfoDto[], pinnedIds: string[]) => {
  const pinned = new Set(pinnedIds);
  return [...models.filter((m) => pinned.has(m.id)), ...models.filter((m) => !pinned.has(m.id))];
};

/** True when the model id or capability contains the search text. */
export const matchesModelSearch = (model: LlmModelInfoDto, search: string) => {
  const query = search.trim().toLowerCase();
  if (!query) return true;
  const capability = model.capability?.toLowerCase() ?? "";
  const capabilityLabel = formatCapabilityLabel(model.capability)?.toLowerCase() ?? "";
  return (
    model.id.toLowerCase().includes(query) ||
    capability.includes(query) ||
    capabilityLabel.includes(query)
  );
};

type ListVisibleModelsInput = {
  models: LlmModelInfoDto[];
  enabledModelIds: string[];
  view: ModelView;
  search: string;
};

/**
 * Returns the rows to show. The Enabled view also lists enabled models the provider's
 * catalog no longer returns, so they can still be switched off.
 */
export const listVisibleModels = ({
  models,
  enabledModelIds,
  view,
  search,
}: ListVisibleModelsInput): LlmModelInfoDto[] => {
  if (view === "all") return models.filter((m) => matchesModelSearch(m, search));

  const enabled = new Set(enabledModelIds);
  const listedIds = new Set(models.map((m) => m.id));
  const unlisted = enabledModelIds
    .filter((id) => !listedIds.has(id))
    .map((id): LlmModelInfoDto => ({ id }));
  return [...models.filter((m) => enabled.has(m.id)), ...unlisted].filter((m) =>
    matchesModelSearch(m, search),
  );
};

export type ShownSelection = "all" | "some" | "none";

/** Tells whether all, some, or none of the shown models are enabled; an empty list counts as none. */
export const getShownSelection = (
  shownModels: LlmModelInfoDto[],
  enabledModelIds: string[],
): ShownSelection => {
  const enabled = new Set(enabledModelIds);
  const enabledCount = shownModels.filter((m) => enabled.has(m.id)).length;
  if (enabledCount === 0) return "none";
  return enabledCount === shownModels.length ? "all" : "some";
};

/** Adds the models to the enabled set, or removes them, keeping both saved lists in step. */
export const applyModelsEnabled = (
  state: { enabledModelIds: string[]; enabledModels: EnabledModelDto[] },
  models: LlmModelInfoDto[],
  enable: boolean,
) => {
  const targetIds = new Set(models.map((m) => m.id));
  if (!enable) {
    return {
      enabledModelIds: state.enabledModelIds.filter((id) => !targetIds.has(id)),
      enabledModels: state.enabledModels.filter((m) => !targetIds.has(m.modelId)),
    };
  }

  const alreadyEnabled = new Set(state.enabledModelIds);
  const added = models.filter((m) => !alreadyEnabled.has(m.id));
  return {
    enabledModelIds: [...state.enabledModelIds, ...added.map((m) => m.id)],
    enabledModels: [
      ...state.enabledModels,
      ...added.map((m) => ({ modelId: m.id, capability: toModelCapability(m.capability) })),
    ],
  };
};
