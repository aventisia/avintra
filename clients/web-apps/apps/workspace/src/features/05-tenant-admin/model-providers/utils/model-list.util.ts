import { toModelCapability } from "@avplatform/ui/utils/model-capability.util";

import { EnabledModelDto } from "../dtos/enabled-model.dto";
import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";

/** Lists the models whose ids are in `pinnedIds` first and keeps the catalog order within each group. */
export const orderPinnedFirst = (models: LlmModelInfoDto[], pinnedIds: string[]) => {
  const pinned = new Set(pinnedIds);
  return [...models.filter((m) => pinned.has(m.id)), ...models.filter((m) => !pinned.has(m.id))];
};

export type ShownSelection = "all" | "some" | "none";

/** Tells whether all, some, or none of the shown rows are enabled; an empty list counts as none. */
export const getShownSelection = (shownRows: { isEnabled: boolean }[]): ShownSelection => {
  const enabledCount = shownRows.filter((row) => row.isEnabled).length;
  if (enabledCount === 0) return "none";
  return enabledCount === shownRows.length ? "all" : "some";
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
