import { modelDisplayName, modelSupportsEffort, modelSupportsWebSearch } from "@avplatform/chat";
import { type ModelProviderEnum } from "@avplatform/ui/enums";

import { type HomeChatModelDto } from "../dtos/home-chat-model.dto";

/** A model shown in the Home composer's model picker. */
export type HomeChatModel = {
  key: string;
  /** LiteLLM provider name sent to the pipeline. */
  provider: string;
  providerLabel: string;
  modelId: string;
  label: string;
  supportsEffort: boolean;
  supportsWebSearch: boolean;
  /** Provider logo for the picker heading, when the tenant's provider has a brand asset. */
  providerIcon?: string;
  /** True when the platform pays for the model instead of the workspace's credential. */
  usesPlatformCredits: boolean;
  /** Shown under the label when the option carries a note, such as platform billing. */
  detail?: string;
};

/** A provider group in the Home composer's model picker. */
export type HomeChatModelGroup = {
  provider: string;
  label: string;
  icon?: string;
  models: HomeChatModel[];
};

/** LiteLLM provider names accepted by the llmpipeline chat API, keyed by the names either side reports. */
export const PIPELINE_PROVIDERS: Record<string, string> = {
  openai: "openai",
  ollama: "ollama",
  deepinfra: "deepinfra",
  gemini: "googlegemini",
  googlegemini: "googlegemini",
  anthropic: "anthropic",
  openrouter: "openrouter",
};

const PROVIDER_LABELS: Record<string, string> = {
  openai: "OpenAI",
  ollama: "Ollama",
  deepinfra: "DeepInfra",
  googlegemini: "Google Gemini",
  anthropic: "Anthropic",
  openrouter: "OpenRouter",
};

const PLATFORM_GROUP_PROVIDER = "aventisia-platform";
const PLATFORM_GROUP_LABEL = "Aventisia";
const PLATFORM_CREDITS_DETAIL = "Runs on platform credits";

const toPipelineProvider = (providerName: string) =>
  PIPELINE_PROVIDERS[providerName.trim().toLowerCase()] ?? null;

const MODEL_ID_PREFIXES: Record<string, readonly string[]> = {
  // IMPORTANT NOTE: Gemini catalogs prefix their models with gemini/, google/ or googleai/ while the pipeline provider is googlegemini.
  googlegemini: ["googlegemini", "gemini", "google", "googleai"],
};

/** Strips a provider alias prefix and a legacy token-limit suffix from a model ID. */
export const toModelId = (provider: string, modelId: string) => {
  const trimmed = modelId.trim();
  const lower = trimmed.toLowerCase();
  const prefixes = MODEL_ID_PREFIXES[provider] ?? [provider];
  const prefix = prefixes.find((candidate) => lower.startsWith(`${candidate}/`));
  const unprefixed = prefix ? trimmed.slice(prefix.length + 1) : trimmed;
  return unprefixed.replace(/\/\d+$/, "");
};

const createModel = (
  row: HomeChatModelDto,
  provider: string,
  providerIcon?: string,
): HomeChatModel | null => {
  const modelId = toModelId(provider, row.modelId);
  if (!modelId) return null;
  return {
    key: `${provider}::${modelId}`,
    provider,
    providerLabel: PROVIDER_LABELS[provider] ?? provider,
    modelId,
    label: modelDisplayName(modelId),
    supportsEffort: modelSupportsEffort(provider, modelId),
    // IMPORTANT NOTE: platform credits never charge a provider's per-search fee, so search needs the workspace's own key.
    supportsWebSearch: !row.usesPlatformCredits && modelSupportsWebSearch(provider, modelId),
    providerIcon: row.usesPlatformCredits ? undefined : providerIcon,
    usesPlatformCredits: row.usesPlatformCredits,
  };
};

/** One model per provider and name, so an alias hides its dated snapshot and a prefixed copy; the shortest ID stays. */
const keepShortestIdPerName = (models: HomeChatModel[]) => {
  const byName = new Map<string, HomeChatModel>();
  for (const model of models) {
    const name = `${model.provider}::${model.label}`;
    const kept = byName.get(name);
    if (
      !kept ||
      model.modelId.length < kept.modelId.length ||
      (model.modelId.length === kept.modelId.length &&
        kept.usesPlatformCredits &&
        !model.usesPlatformCredits)
    ) {
      byName.set(name, model);
    }
  }
  return [...byName.values()];
};

/** Maps the models Home chat may offer to picker options, dropping aliases. */
export const buildHomeChatModels = (
  rows: readonly HomeChatModelDto[],
  getProviderIcon?: (providerType: ModelProviderEnum) => string | undefined,
): HomeChatModel[] => {
  const models: HomeChatModel[] = [];
  for (const row of rows) {
    const provider = toPipelineProvider(row.providerType);
    if (!provider) continue;

    const model = createModel(row, provider, getProviderIcon?.(row.providerType));
    if (model) models.push(model);
  }
  return keepShortestIdPerName(models);
};

/** Groups workspace models by provider and puts platform-credit models in one trailing Aventisia group. */
export const groupHomeChatModels = (models: readonly HomeChatModel[]): HomeChatModelGroup[] => {
  const byProvider = new Map<string, HomeChatModelGroup>();
  const platformModels: HomeChatModel[] = [];

  for (const model of models) {
    if (model.usesPlatformCredits) {
      platformModels.push({ ...model, detail: PLATFORM_CREDITS_DETAIL });
      continue;
    }

    const group = byProvider.get(model.provider) ?? {
      provider: model.provider,
      label: model.providerLabel,
      icon: model.providerIcon,
      models: [],
    };
    group.models.push(model);
    byProvider.set(model.provider, group);
  }

  const groups = [...byProvider.values()];
  if (platformModels.length > 0) {
    groups.push({
      provider: PLATFORM_GROUP_PROVIDER,
      label: PLATFORM_GROUP_LABEL,
      models: platformModels,
    });
  }

  return groups;
};

/** Builds the single model an agent chat shows and locks, from the agent's configured provider and model. */
export const createHomeChatAgentModel = (
  provider: string,
  rawModelId: string,
  providerIcon?: string,
): HomeChatModel | null => {
  const pipelineProvider =
    PIPELINE_PROVIDERS[provider.trim().toLowerCase()] ?? provider.trim().toLowerCase();
  const modelId = toModelId(pipelineProvider, rawModelId);
  if (!modelId) return null;
  return {
    key: `${pipelineProvider}::${modelId}`,
    provider: pipelineProvider,
    providerLabel: PROVIDER_LABELS[pipelineProvider] ?? pipelineProvider,
    modelId,
    label: modelDisplayName(modelId),
    providerIcon,
    supportsEffort: modelSupportsEffort(pipelineProvider, modelId),
    // IMPORTANT NOTE: platform credits never charge a provider's per-search fee, and the locked agent picker carries no workspace key, so search stays off.
    supportsWebSearch: false,
    usesPlatformCredits: false,
  };
};
