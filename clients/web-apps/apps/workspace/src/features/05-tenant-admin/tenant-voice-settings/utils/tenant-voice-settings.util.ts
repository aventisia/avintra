import { ModelCapabilityEnum, ModelProviderEnum } from "@avplatform/ui/enums";

import {
  type TenantEnabledModelDto,
  modelProviderDefinitions,
} from "@/features/05-tenant-admin/model-providers";
import { toPipelineModelId } from "@/utils/pipeline-model-id.util";

import {
  RECOMMENDED_VOICE_MODELS,
  RecommendedVoiceModel,
} from "../constants/recommended-voice-models.constant";
import {
  TenantVoiceSettingsDto,
  TenantVoiceSettingsUpdateDto,
} from "../dtos/tenant-voice-settings.dto";

/** The Dictation choice that runs the platform model on platform credits. */
export const PLATFORM_DICTATION_CHOICE = "__platform__";

/** The Read aloud choice that speaks with the browser's built-in voice. */
export const BROWSER_VOICE_CHOICE = "__browser__";

/** A selectable speech model on the Voice page. */
export type VoiceModelOption = {
  /** The value stored in the selection control. */
  value: string;
  providerType: ModelProviderEnum;
  providerLabel: string;
  /** The canonical model identifier. */
  modelId: string;
  recommended: boolean;
};

/** The editable Voice page draft. */
export type VoiceSettingsDraft = {
  dictationEnabled: boolean;
  dictationChoice: string;
  /** The hidden saved Dictation choice to send while a fallback warning is shown. */
  dictationSavedChoice: string | null;
  readAloudEnabled: boolean;
  readAloudChoice: string;
  /** The hidden saved Read aloud choice to send while a fallback warning is shown. */
  readAloudSavedChoice: string | null;
  readAloudVoiceId: string | null;
  /** The hidden saved Read aloud voice to send with the hidden saved model choice. */
  readAloudSavedVoiceId: string | null;
};

type ModelProviderEntry = {
  key: string;
  value: ModelProviderEnum;
  backendName: string;
};

const compactProvider = (provider: string) =>
  provider
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");

const PROVIDER_ALIASES: Record<string, string> = {
  google: "gemini",
  googlegemini: "gemini",
  googleai: "gemini",
  vertex: "vertexai",
};

// IMPORTANT NOTE: the backend serializes LLMProviderTypesEnum member names while the
// generated frontend enum values are LiteLLM tokens; normalize both through one lookup.
const PROVIDER_ENTRIES: ModelProviderEntry[] = Object.entries(ModelProviderEnum).map(
  ([key, value]) => ({
    key,
    value: value as ModelProviderEnum,
    backendName: key === "Google" ? "Gemini" : key,
  }),
);

const PROVIDER_ENTRY_BY_COMPACT = new Map<string, ModelProviderEntry>();
for (const entry of PROVIDER_ENTRIES) {
  for (const candidate of [entry.key, entry.value, entry.backendName]) {
    const compact = compactProvider(candidate);
    if (!PROVIDER_ENTRY_BY_COMPACT.has(compact)) {
      PROVIDER_ENTRY_BY_COMPACT.set(compact, entry);
    }
  }
}

const resolveProviderEntry = (providerType: ModelProviderEnum | string) => {
  const compact = compactProvider(providerType);
  const direct = PROVIDER_ENTRY_BY_COMPACT.get(compact);
  if (direct) return direct;
  const alias = PROVIDER_ALIASES[compact];
  return alias ? PROVIDER_ENTRY_BY_COMPACT.get(alias) : undefined;
};

const canonicalProviderType = (providerType: ModelProviderEnum | string): ModelProviderEnum =>
  resolveProviderEntry(providerType)?.value ?? (providerType as ModelProviderEnum);

const toPipelineProvider = (providerType: ModelProviderEnum | string) => {
  const entry = resolveProviderEntry(providerType);
  if (!entry) return providerType.trim().toLowerCase();
  if (entry.key === "Google") return "googlegemini";
  return entry.value.toLowerCase();
};

const toBackendProviderType = (providerType: ModelProviderEnum | string) =>
  resolveProviderEntry(providerType)?.backendName ?? providerType;

/** The display label for a provider on the Voice page. */
export const getVoiceProviderLabel = (providerType: ModelProviderEnum | string) => {
  const canonicalProvider = canonicalProviderType(providerType);
  return (
    modelProviderDefinitions.find(
      (provider) => canonicalProviderType(provider.value) === canonicalProvider,
    )?.label ??
    resolveProviderEntry(canonicalProvider)?.key ??
    String(providerType)
  );
};

/** Strips the provider's catalog prefixes and a legacy token-limit suffix from a speech model ID. */
export const toVoiceModelId = (providerType: ModelProviderEnum, modelId: string) =>
  toPipelineModelId(toPipelineProvider(providerType), modelId);

/** The selection value for a provider's speech model. */
export const toVoiceModelChoice = (providerType: ModelProviderEnum, modelId: string) => {
  const provider = canonicalProviderType(providerType);
  return `${provider}::${toVoiceModelId(provider, modelId)}`;
};

/** Reads the provider and canonical model ID back from a model selection value. */
export const parseVoiceModelChoice = (choice: string) => {
  const separator = choice.indexOf("::");
  if (separator <= 0) return null;
  const providerType = canonicalProviderType(choice.slice(0, separator));
  const modelId = choice.slice(separator + 2);
  if (!modelId) return null;
  return { providerType, modelId };
};

/** Maps the enabled speech models to selectable options, with recommended models first. */
export const buildVoiceModelOptions = (
  models: readonly TenantEnabledModelDto[],
  capability: ModelCapabilityEnum,
  recommendedModels: readonly RecommendedVoiceModel[] = RECOMMENDED_VOICE_MODELS,
): VoiceModelOption[] => {
  const recommendedKeys = new Set(
    recommendedModels
      .filter((model) => model.capability === capability)
      .map((model) => toVoiceModelChoice(model.providerType, model.modelId).toLowerCase()),
  );
  const options = new Map<string, VoiceModelOption>();

  for (const model of models) {
    if (model.capability !== capability) continue;
    const providerType = canonicalProviderType(model.providerType);
    const modelId = toVoiceModelId(providerType, model.modelId);
    if (!modelId) continue;
    const value = `${providerType}::${modelId}`;
    if (options.has(value)) continue;
    const providerLabel = getVoiceProviderLabel(providerType);
    options.set(value, {
      value,
      providerType,
      providerLabel,
      modelId,
      recommended: recommendedKeys.has(value.toLowerCase()),
    });
  }

  return [...options.values()].sort(
    (left, right) =>
      Number(right.recommended) - Number(left.recommended) ||
      left.providerLabel.localeCompare(right.providerLabel) ||
      left.modelId.localeCompare(right.modelId),
  );
};

const buildSavedModelChoice = (
  savedChoiceInEffect: boolean | null,
  savedProviderType: ModelProviderEnum | null,
  savedModelId: string | null,
) => {
  if (savedChoiceInEffect !== false || !savedProviderType || !savedModelId) return null;
  return toVoiceModelChoice(savedProviderType, savedModelId);
};

const buildSavedDictationChoice = (settings: TenantVoiceSettingsDto) => {
  if (settings.dictation.savedChoiceInEffect !== false) return null;
  if (settings.dictation.savedUsesPlatformCredits === true) return PLATFORM_DICTATION_CHOICE;
  return buildSavedModelChoice(
    settings.dictation.savedChoiceInEffect,
    settings.dictation.savedProviderType,
    settings.dictation.savedModelId,
  );
};

/** Starts a draft from the effective settings returned for the workspace, keeping hidden saved choices. */
export const buildVoiceDraft = (settings: TenantVoiceSettingsDto): VoiceSettingsDraft => ({
  dictationEnabled: settings.dictation.enabled,
  dictationChoice: settings.dictation.usesPlatformCredits
    ? PLATFORM_DICTATION_CHOICE
    : toVoiceModelChoice(settings.dictation.providerType, settings.dictation.modelId),
  dictationSavedChoice: buildSavedDictationChoice(settings),
  readAloudEnabled: settings.readAloud.enabled,
  readAloudChoice:
    settings.readAloud.providerType && settings.readAloud.modelId
      ? toVoiceModelChoice(settings.readAloud.providerType, settings.readAloud.modelId)
      : BROWSER_VOICE_CHOICE,
  readAloudSavedChoice: buildSavedModelChoice(
    settings.readAloud.savedChoiceInEffect,
    settings.readAloud.savedProviderType,
    settings.readAloud.savedModelId,
  ),
  readAloudVoiceId: settings.readAloud.voiceId,
  readAloudSavedVoiceId:
    settings.readAloud.savedChoiceInEffect === false ? settings.readAloud.savedVoiceId : null,
});

/** True when the draft differs from the saved settings. */
export const isVoiceDraftDirty = (saved: VoiceSettingsDraft, draft: VoiceSettingsDraft) =>
  saved.dictationEnabled !== draft.dictationEnabled ||
  saved.dictationChoice !== draft.dictationChoice ||
  saved.dictationSavedChoice !== draft.dictationSavedChoice ||
  saved.readAloudEnabled !== draft.readAloudEnabled ||
  saved.readAloudChoice !== draft.readAloudChoice ||
  saved.readAloudSavedChoice !== draft.readAloudSavedChoice ||
  saved.readAloudVoiceId !== draft.readAloudVoiceId ||
  saved.readAloudSavedVoiceId !== draft.readAloudSavedVoiceId;

/** Builds the update body from a draft, or null when a selection cannot be read. */
export const buildVoiceSettingsUpdatePayload = (
  draft: VoiceSettingsDraft,
): TenantVoiceSettingsUpdateDto | null => {
  const dictationChoice = draft.dictationSavedChoice ?? draft.dictationChoice;
  let dictation: TenantVoiceSettingsUpdateDto["dictation"];
  if (dictationChoice === PLATFORM_DICTATION_CHOICE) {
    dictation = {
      enabled: draft.dictationEnabled,
      usesPlatformCredits: true,
      providerType: null,
      modelId: null,
    };
  } else {
    const choice = parseVoiceModelChoice(dictationChoice);
    if (!choice) return null;
    dictation = {
      enabled: draft.dictationEnabled,
      usesPlatformCredits: false,
      providerType: toBackendProviderType(choice.providerType) as ModelProviderEnum,
      modelId: choice.modelId,
    };
  }

  const readAloudChoice = draft.readAloudSavedChoice ?? draft.readAloudChoice;
  let readAloud: TenantVoiceSettingsUpdateDto["readAloud"];
  if (readAloudChoice === BROWSER_VOICE_CHOICE) {
    readAloud = {
      enabled: draft.readAloudEnabled,
      providerType: null,
      modelId: null,
      voiceId: null,
    };
  } else {
    const choice = parseVoiceModelChoice(readAloudChoice);
    if (!choice) return null;
    readAloud = {
      enabled: draft.readAloudEnabled,
      providerType: toBackendProviderType(choice.providerType) as ModelProviderEnum,
      modelId: choice.modelId,
      voiceId: draft.readAloudSavedChoice ? draft.readAloudSavedVoiceId : draft.readAloudVoiceId,
    };
  }

  return { dictation, readAloud };
};
