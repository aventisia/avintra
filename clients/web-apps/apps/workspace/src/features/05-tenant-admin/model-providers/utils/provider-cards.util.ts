import { type ModelProviderDefinition } from "../constants/model-provider-definitions";
import { TenantModelProviderDto } from "../dtos/model-provider-dto";

export type ProviderCardEntry = {
  provider: ModelProviderDefinition;
  config?: TenantModelProviderDto;
};

type GroupProviderCardsInput = {
  definitions: ModelProviderDefinition[];
  configs: TenantModelProviderDto[];
  search: string;
};

/**
 * Splits the providers matching the search into those set up for the tenant and those still
 * available. Both keep the definitions' order, so a card never moves when its provider is turned
 * on or off.
 */
export const groupProviderCards = ({ definitions, configs, search }: GroupProviderCardsInput) => {
  const query = search.trim().toLowerCase();
  const configByType = new Map(configs.map((config) => [config.providerType, config]));
  const configured: ProviderCardEntry[] = [];
  const available: ProviderCardEntry[] = [];

  for (const provider of definitions) {
    if (query && !provider.label.toLowerCase().includes(query)) continue;
    const config = configByType.get(provider.value);
    if (config) configured.push({ provider, config });
    else available.push({ provider });
  }

  return { configured, available };
};
