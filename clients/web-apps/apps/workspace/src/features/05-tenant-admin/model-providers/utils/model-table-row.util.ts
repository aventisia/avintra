import type { TableCNFilterOption } from "@avplatform/ui/table-cn";
import { formatCapabilityLabel } from "@avplatform/ui/utils/model-capability.util";

import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";
import { orderPinnedFirst } from "./model-list.util";
import { getModelModalities } from "./supported-modalities.util";

const TOKENS_PER_MILLION = 1_000_000;

export type ModelTableRow = {
  model: LlmModelInfoDto;
  id: string;
  isEnabled: boolean;
  /** False for an enabled model the provider's catalog no longer returns. */
  isListed: boolean;
  capabilityLabel: string | null;
  modalities: string[];
  contextWindow: number | undefined;
  maxOutputTokens: number | undefined;
  inputPricePerMillion: number | undefined;
  outputPricePerMillion: number | undefined;
  cacheReadPricePerMillion: number | undefined;
  cacheWritePricePerMillion: number | undefined;
};

type BuildModelTableRowsInput = {
  models: LlmModelInfoDto[];
  enabledModelIds: string[];
  pinnedModelIds: string[];
};

const toPricePerMillion = (costPerToken?: number | null) =>
  typeof costPerToken === "number" ? costPerToken * TOKENS_PER_MILLION : undefined;

const getCacheWriteCost = (model: LlmModelInfoDto) => {
  const cost = model.metadata?.cache_creation_input_token_cost;
  return typeof cost === "number" ? cost : undefined;
};

const toRow = (model: LlmModelInfoDto, enabledIds: Set<string>, listedIds: Set<string>) => ({
  model,
  id: model.id,
  isEnabled: enabledIds.has(model.id),
  isListed: listedIds.has(model.id),
  capabilityLabel: formatCapabilityLabel(model.capability),
  modalities: getModelModalities(model),
  contextWindow: model.max_input_tokens ?? undefined,
  maxOutputTokens: model.max_output_tokens ?? undefined,
  inputPricePerMillion: toPricePerMillion(model.input_cost_per_token),
  outputPricePerMillion: toPricePerMillion(model.output_cost_per_token),
  cacheReadPricePerMillion: toPricePerMillion(model.cache_read_input_token_cost),
  cacheWritePricePerMillion: toPricePerMillion(getCacheWriteCost(model)),
});

/**
 * One row per catalog model plus one per enabled model the catalog no longer returns, so it can
 * still be switched off. Models enabled when the page opened come first.
 */
export const buildModelTableRows = ({
  models,
  enabledModelIds,
  pinnedModelIds,
}: BuildModelTableRowsInput): ModelTableRow[] => {
  const listedIds = new Set(models.map((m) => m.id));
  const enabledIds = new Set(enabledModelIds);
  const unlisted = enabledModelIds
    .filter((id) => !listedIds.has(id))
    .map((id): LlmModelInfoDto => ({ id }));

  return orderPinnedFirst([...models, ...unlisted], pinnedModelIds).map((model) =>
    toRow(model, enabledIds, listedIds),
  );
};

const toSortedOptions = (labels: string[]): TableCNFilterOption[] =>
  [...new Set(labels)].sort().map((label) => ({ label, value: label }));

/** The capability and modality choices the catalog offers, for the table's filters. */
export const getModelFilterOptions = (models: LlmModelInfoDto[]) => ({
  types: toSortedOptions(
    models.map((m) => formatCapabilityLabel(m.capability)).filter((l): l is string => Boolean(l)),
  ),
  modalities: toSortedOptions(models.flatMap(getModelModalities)),
});

const trimDecimals = (value: number, digits: number) => Number(value.toFixed(digits)).toString();

/** `200000` → `200K`, `1000000` → `1M`. */
export const formatTokenCount = (count: number) => {
  if (count >= TOKENS_PER_MILLION) return `${trimDecimals(count / TOKENS_PER_MILLION, 1)}M`;
  if (count >= 1000) return `${trimDecimals(count / 1000, 1)}K`;
  return String(count);
};

/** `3` → `$3`, `0.25` → `$0.25`, `0.0001` → `<$0.01`. */
export const formatPricePerMillion = (price: number) => {
  if (price > 0 && price < 0.01) return "<$0.01";
  return `$${trimDecimals(price, 2)}`;
};
