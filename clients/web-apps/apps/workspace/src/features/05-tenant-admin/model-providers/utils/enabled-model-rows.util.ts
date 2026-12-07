import { EnabledModelDto } from "../dtos/enabled-model.dto";
import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";

/**
 * Returns the provider's models with a row added in front for every saved enabled model the
 * provider's list does not return, so an admin can always see and switch off what is enabled.
 */
export const withEnabledModelRows = (
  providerModels: LlmModelInfoDto[],
  savedEnabledModels: EnabledModelDto[],
): LlmModelInfoDto[] => {
  const listedIds = new Set(providerModels.map((model) => model.id));
  const missingRows = savedEnabledModels
    .filter((enabledModel) => !listedIds.has(enabledModel.modelId))
    .map((enabledModel): LlmModelInfoDto => ({
      id: enabledModel.modelId,
      capability: enabledModel.capability,
    }));
  return [...missingRows, ...providerModels];
};
