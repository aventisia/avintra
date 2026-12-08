import { type ModelProviderDefinition } from "../constants/model-provider-definitions";
import { POPULAR_MODEL_PROVIDERS } from "../constants/popular-model-providers.constant";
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
 * Splits the providers matching the search into those set up for the tenant, the popular ones
 * still to set up (most popular first) and all the others. Every other group keeps the
 * definitions' order, so a card never moves when its provider is turned on or off.
 */
export const groupProviderCards = ({ definitions, configs, search }: GroupProviderCardsInput) => {
  const query = search.trim().toLowerCase();
  const configByType = new Map(configs.map((config) => [config.providerType, config]));
  const configured: ProviderCardEntry[] = [];
  const popular: ProviderCardEntry[] = [];
  const other: ProviderCardEntry[] = [];

  for (const provider of definitions) {
    if (query && !provider.label.toLowerCase().includes(query)) continue;
    const config = configByType.get(provider.value);
    if (config) configured.push({ provider, config });
    else if (POPULAR_MODEL_PROVIDERS.includes(provider.value)) popular.push({ provider });
    else other.push({ provider });
  }

  popular.sort(
    (a, b) =>
      POPULAR_MODEL_PROVIDERS.indexOf(a.provider.value) -
      POPULAR_MODEL_PROVIDERS.indexOf(b.provider.value),
  );

  return { configured, popular, other };
};
