import { Switch } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { ModelCapabilityEnum } from "@avplatform/ui/enums";
import {
  FormControl,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
  InputField,
  SelectField,
  SwitchField,
} from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import { type ModelGroup, ModelPicker } from "@avplatform/ui/model-picker";
import { useEffect, useMemo, useRef, useState } from "react";
import { Controller, useController, useFormContext } from "react-hook-form";

import { SliderField } from "@/components/Slider/SliderField";
import {
  Model,
  getSpecialtyFromNode,
  isExecutableRealtimeProvider,
  modelProviders,
} from "@/features/dynamic-config-panel/constants/model-providers";
import { SearchableSelectField } from "@/react-toolkit/ui/searchable-select/SearchableSelectField";
import { getProviderBrandIcon } from "@/utils/provider-brand-icons.util";
import { BUNDLED_ICON_DARK_CLASS } from "@/utils/resolve-asset-src.util";

import { embeddingModelProviders } from "../../constants/embedding-model-providers";
import { sttModelProviders } from "../../constants/stt-model-provider";
import { ttsModelProviders } from "../../constants/tts-model-provider";
import { useFetchTenantEnabledModels } from "../../hooks/useFetchTenantEnabledModels.hook";
import { LLMProviderType } from "../../types/llm-provider.type";
import { getElevenLabsRealtimeHint } from "../../utils/elevenLabsRealtimeHint.util";
import { createHasEnabledModels } from "../../utils/hasEnabledModels.util";
import { decodeModelKey, encodeModelKey } from "../../utils/model-key.util";
import { uniqueAndNormalizeArray } from "../../utils/uniqueAndNormalizeArray";
import { GroupedFieldsWrapper } from "./GroupedFieldsWrapper";
import { VaultCredentialSelectField } from "./VaultCredentialSelectField";
import { VoiceConfigField } from "./VoiceConfigField";

type ModelConfigFieldProps = {
  /** The name of the form field. */
  name: string;
  /** If true, show the JSON output toggle in the model settings. */
  showJsonOutput?: boolean;
  specialty?: "stt" | "tts";
  hideByok?: boolean;
  /** Hides the voice, language, and speed pickers when the caller renders its own. */
  hideVoiceConfig?: boolean;
  /** Renders the fields without the named group wrapper when the caller provides one. */
  hideGroup?: boolean;
  /** Lays the provider, model, and credential pickers out side by side when the panel is wide. */
  inline?: boolean;
  /** Disables every model control (read-only history). */
  disabled?: boolean;
};

const PROVIDER_MAP: Record<string, string> = {
  openai: "OpenAI",
  googlegemini: "Gemini",
  openrouter: "OpenRouter",
  anthropic: "Anthropic",
  elevenlabs: "ElevenLabs",
  ollama: "Ollama",
  ollamacloud: "OllamaCloud",
  groq: "Groq",
  mistral: "Mistral",
  azure: "Azure",
  vertex_ai: "VertexAi",
  xai: "Xai",
  bedrock: "Bedrock",
  amazon_nova: "AmazonNova",
};

const ModelConfigField = ({
  name,
  showJsonOutput = true,
  specialty,
  hideByok = false,
  hideVoiceConfig = false,
  hideGroup = false,
  inline = false,
  disabled = false,
}: ModelConfigFieldProps) => {
  const [isInitialized, setIsInitialized] = useState(false);

  const { control, setValue, watch, formState } = useFormContext();
  const readOnly = disabled || formState.disabled;
  const nodeKey = name.replace("__ModelConfig__", "");

  const isStt = specialty === "stt" || nodeKey === "SpeechToText";
  const isTts = specialty === "tts" || nodeKey === "TextToSpeech";
  const isEmbedding = nodeKey === "Embedding";
  const isRealtime = name === "__ModelConfig__RealtimeVoice";
  const isImage = nodeKey === "Image";
  const isSpeechSpecialty = specialty === "stt" || specialty === "tts";

  const configCapability = isRealtime
    ? ModelCapabilityEnum.Realtime
    : isStt
      ? ModelCapabilityEnum.Stt
      : isTts
        ? ModelCapabilityEnum.Tts
        : isEmbedding
          ? ModelCapabilityEnum.Embedding
          : isImage
            ? ModelCapabilityEnum.ImageGeneration
            : ModelCapabilityEnum.Text;

  const fieldNames = useMemo(
    () =>
      ({
        credential_name: `${name}.credential_name`,
        provider: `${name}.provider`,
        model: `${name}.model`,
        voice: `${name}.voice`,
        temperature: `${name}.temperature`,
        top_p: `${name}.top_p`,
        is_json_output: `${name}.is_json_output`,
        max_output_tokens: `${name}.max_output_tokens`,
        reasoning_effort: `${name}.reasoning_effort`,
      }) as const,
    [name],
  );

  const { field: providerField } = useController({
    name: fieldNames.provider,
    control,
  });
  const { field: modelField } = useController({
    name: fieldNames.model,
    control,
  });
  const { field: temperatureField } = useController({
    name: fieldNames.temperature,
    control,
  });
  const { field: topPField } = useController({
    name: fieldNames.top_p,
    control,
  });

  const providerValue = providerField.value;

  // IMPORTANT NOTE: The BYOK switch only shows or hides the credential picker. A non-blank credential
  // keeps the picker visible so a saved setup reopens in BYOK view, and nodes that hide the switch
  // (voice sub-configs) stay in BYOK view; requests are driven by the credential alone.
  const credentialName = watch(fieldNames.credential_name);
  // IMPORTANT NOTE: image models are workspace-credential (BYOK) only — the platform hosts
  // no image models and has no image credit mapping — so the Image node opens in BYOK view.
  const [byokView, setByokView] = useState(isImage);
  const showByok = hideByok || byokView || Boolean(String(credentialName ?? "").trim());

  useEffect(() => {
    setByokView(isImage);
  }, [name, isImage]);

  const enabledModelsQuery = useFetchTenantEnabledModels(
    isRealtime ? undefined : configCapability,
    showByok,
  );
  // IMPORTANT NOTE: the Image node has an Operation selector (Generate vs
  // Analyse). Generate lists image generation + editing models that draw;
  // Analyse lists text + image generation models that answer in words
  // (conversational image models live under generation). A model enabled for
  // several capabilities appears in several lists, so dedupe on merge.
  const imageEditModelsQuery = useFetchTenantEnabledModels(
    ModelCapabilityEnum.ImageEdit,
    isImage && showByok,
  );
  const imageTextModelsQuery = useFetchTenantEnabledModels(
    ModelCapabilityEnum.Text,
    isImage && showByok,
  );
  const imageOperation = watch("Operation");
  const isAnalyse = isImage && String(imageOperation ?? "generate").toLowerCase() === "analyse";
  const enabledModels = useMemo(() => {
    const models = enabledModelsQuery.data?.data ?? [];
    if (isRealtime) {
      return models.filter((model) => model.capability === ModelCapabilityEnum.Realtime);
    }
    if (!isImage) return models;
    // IMPORTANT NOTE: a model enabled for several capabilities appears in
    // several lists, so dedupe here instead of relying on downstream helpers.
    const seen = new Set<string>();
    const lists = isAnalyse
      ? [imageTextModelsQuery.data?.data ?? [], models]
      : [models, imageEditModelsQuery.data?.data ?? []];
    return lists.flat().filter((model) => {
      const key = `${model.providerType}/${model.modelId}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [
    isImage,
    isRealtime,
    isAnalyse,
    enabledModelsQuery.data,
    imageEditModelsQuery.data,
    imageTextModelsQuery.data,
  ]);
  const isLoading =
    enabledModelsQuery.isLoading ||
    (isImage && imageEditModelsQuery.isLoading) ||
    (isImage && imageTextModelsQuery.isLoading);
  const isError =
    enabledModelsQuery.isError ||
    (isImage && imageEditModelsQuery.isError) ||
    (isImage && imageTextModelsQuery.isError);
  const refetchEnabledModels = () => {
    void enabledModelsQuery.refetch();
    if (!isImage) return;
    void imageEditModelsQuery.refetch();
    void imageTextModelsQuery.refetch();
  };

  const enabledModelIdsByProvider = useMemo(() => {
    const idsByBackendType: Record<string, string[]> = {};
    for (const model of enabledModels) {
      (idsByBackendType[model.providerType] ??= []).push(model.modelId);
    }

    const idsByStudioProvider: Record<string, string[]> = {};
    for (const [studioValue, backendType] of Object.entries(PROVIDER_MAP)) {
      const ids = idsByBackendType[backendType];
      if (ids?.length) idsByStudioProvider[studioValue] = ids;
    }
    return idsByStudioProvider;
  }, [enabledModels]);

  const isProviderEnabled = useMemo(
    () => createHasEnabledModels(enabledModelIdsByProvider),
    [enabledModelIdsByProvider],
  );

  const prevProvider = useRef(providerValue);

  const enableModelSetup = useMemo(
    () => ["__ModelConfig__Inferencing", "__ModelConfig__Conversation"].includes(name),
    [name],
  );

  // IMPORTANT NOTE: Reasoning effort has no explicit "unset" state, so ChatAgent nodes that stored a
  // null/empty value or pre-date the field fall back to the default "medium". Scoped to the
  // conversation model so other model configs are untouched.
  const reasoningEffortValue = watch(fieldNames.reasoning_effort);
  useEffect(() => {
    if (readOnly) return;
    if (name !== "__ModelConfig__Conversation") return;
    if (reasoningEffortValue == null || reasoningEffortValue === "") {
      setValue(fieldNames.reasoning_effort, "medium", { shouldDirty: false });
    }
  }, [readOnly, name, reasoningEffortValue, setValue, fieldNames]);

  const currentProviderHasEnabledModels = useMemo(() => {
    if (!showByok) return true;
    return isProviderEnabled(providerValue);
  }, [showByok, isProviderEnabled, providerValue]);

  const filteredProviders = useMemo(() => {
    const requiredSpecialties = isRealtime
      ? (["realtime"] as const)
      : getSpecialtyFromNode(nodeKey);

    if (isStt || isTts) {
      const speechProviders = isStt ? sttModelProviders : ttsModelProviders;
      if (!showByok) return speechProviders;

      const speechProvidersByValue = new Map(speechProviders.map((p) => [p.value, p]));
      return Object.keys(enabledModelIdsByProvider).map(
        (value): LLMProviderType =>
          speechProvidersByValue.get(value) ?? {
            value,
            label: PROVIDER_MAP[value] ?? value,
            models: [],
          },
      );
    }
    if (isEmbedding) {
      if (!showByok) return embeddingModelProviders;
      return embeddingModelProviders.filter((p) => isProviderEnabled(p.value));
    }
    if (isRealtime && showByok) {
      const realtimeProvidersByValue = new Map(modelProviders.map((p) => [p.value, p]));
      return Object.keys(enabledModelIdsByProvider).map(
        (value): LLMProviderType =>
          realtimeProvidersByValue.get(value) ?? {
            value,
            label: PROVIDER_MAP[value] ?? value,
            models: [],
          },
      );
    }

    const providers = showByok
      ? modelProviders.filter((p) => isProviderEnabled(p.value))
      : modelProviders.filter((p) => p.isEnabled !== false);

    const providersWithModels = providers.map((p) => ({
      ...p,
      models: p.models.filter((m) => {
        const specialtyMatch = requiredSpecialties.every((req) => m.specialty.includes(req));
        return specialtyMatch && m.available;
      }),
    }));
    return isRealtime && !showByok
      ? providersWithModels.filter((p) => p.models.length > 0)
      : providersWithModels;
  }, [
    isStt,
    isTts,
    isEmbedding,
    isRealtime,
    showByok,
    enabledModelIdsByProvider,
    isProviderEnabled,
    nodeKey,
  ]);

  useEffect(() => {
    setIsInitialized(true);
  }, []);

  useEffect(() => {
    if (readOnly || !isInitialized) return;
    if (prevProvider.current === providerValue) return;

    prevProvider.current = providerValue;

    setValue(fieldNames.credential_name, "", { shouldDirty: true });
    setValue(fieldNames.model, "", { shouldDirty: true });
  }, [readOnly, providerValue, isInitialized, setValue, fieldNames]);

  useEffect(() => {
    if (readOnly || !isInitialized || !showByok || isLoading || isError) return;
    if (isProviderEnabled(providerValue)) return;
    setValue(fieldNames.provider, "", { shouldDirty: true });
  }, [
    readOnly,
    isInitialized,
    showByok,
    isLoading,
    isError,
    isProviderEnabled,
    providerValue,
    setValue,
    fieldNames,
  ]);

  const getModelsForProvider = useMemo(
    () => (provider: string) => {
      if (showByok) {
        const enabledIds = enabledModelIdsByProvider[provider] ?? [];
        return uniqueAndNormalizeArray(
          enabledIds.map((id) => ({ value: id, label: id, available: true }) as Model),
        );
      }

      return uniqueAndNormalizeArray(
        filteredProviders.find((p) => p.value === provider)?.models?.filter((m) => m.available) ||
          [],
      );
    },
    [showByok, filteredProviders, enabledModelIdsByProvider],
  );

  const availableModels = useMemo(
    () => getModelsForProvider(providerValue),
    [getModelsForProvider, providerValue],
  );

  const hasEnabledSpeechModels = useMemo(() => {
    if (!isSpeechSpecialty || !showByok) return true;
    return isProviderEnabled(providerValue);
  }, [isSpeechSpecialty, showByok, isProviderEnabled, providerValue]);

  const hasEnabledModelsForSpecialty = useMemo(
    () => Object.keys(enabledModelIdsByProvider).length > 0,
    [enabledModelIdsByProvider],
  );

  const elevenLabsRealtimeHint = useMemo(
    () => getElevenLabsRealtimeHint(enabledModelsQuery.data?.data ?? []),
    [enabledModelsQuery.data],
  );

  const isProviderPickerDisabled =
    showByok && (isLoading || (!isError && !hasEnabledModelsForSpecialty));

  const modelProvidersHref = `${(import.meta.env.VITE_WORKSPACE_PATH ?? "").replace(/\/$/, "")}/tenant/model-providers`;

  const currentModel = useMemo(
    () => availableModels.find((m) => m.value === modelField.value),
    [availableModels, modelField.value],
  );

  const currentProviderLabel = filteredProviders.find((p) => p.value === providerValue)?.label;
  const providerIcon = getProviderBrandIcon(providerValue);
  const basePath = import.meta.env.VITE_STUDIO_PATH?.replace(/\/$/, "") ?? "";

  const modelSelectOptions = useMemo(
    () => availableModels.map((model) => ({ ...model, icon: providerIcon })),
    [availableModels, providerIcon],
  );

  const selectedModelKey =
    providerValue && modelField.value ? encodeModelKey(providerValue, modelField.value) : null;

  const modelPickerGroups = useMemo<ModelGroup[]>(() => {
    if (!inline) return [];
    const groups = filteredProviders
      .map((provider) => {
        const icon = getProviderBrandIcon(provider.value);
        return {
          label: provider.label,
          icon: icon ? basePath + icon : undefined,
          models: getModelsForProvider(provider.value).map((model) => ({
            key: encodeModelKey(provider.value, model.value),
            label: model.label,
            detail: model.value,
          })),
        };
      })
      .filter((group) => group.models.length > 0);

    // IMPORTANT NOTE: a saved model that is no longer offered stays listed, so the field shows it
    // instead of looking empty while the form still holds it.
    if (!selectedModelKey || groups.some((g) => g.models.some((m) => m.key === selectedModelKey)))
      return groups;
    const savedModel = { key: selectedModelKey, label: String(modelField.value) };
    const providerLabel = filteredProviders.find((p) => p.value === providerValue)?.label;
    const savedGroup = groups.find((g) => g.label === providerLabel);
    return savedGroup
      ? groups.map((g) => (g === savedGroup ? { ...g, models: [savedModel, ...g.models] } : g))
      : [...groups, { label: providerLabel ?? providerValue, models: [savedModel] }];
  }, [
    inline,
    filteredProviders,
    getModelsForProvider,
    basePath,
    selectedModelKey,
    modelField.value,
    providerValue,
  ]);

  const pickModel = (key: string | null) => {
    if (readOnly) return;
    const picked = key ? decodeModelKey(key) : null;
    if (!picked) return;
    if (picked.provider !== providerValue) {
      // IMPORTANT NOTE: the provider-change effect clears the model, so it is told this change is
      // already handled and the credential is cleared here with the new provider and model.
      prevProvider.current = picked.provider;
      setValue(fieldNames.provider, picked.provider, { shouldDirty: true });
      setValue(fieldNames.credential_name, "", { shouldDirty: true });
    }
    setValue(fieldNames.model, picked.model, { shouldDirty: true });
  };

  const sliderLayout = inline
    ? { size: "sm" as const, formatValue: (value: number) => value.toFixed(1) }
    : {};

  const modelAdvancedSettings = (
    <>
      <Controller
        {...temperatureField}
        render={({ field }) => (
          <SliderField
            label="Temperature"
            name={field.name}
            min={0}
            max={1.2}
            step={0.1}
            disabled={readOnly}
            {...sliderLayout}
          />
        )}
      />

      <Controller
        {...topPField}
        render={({ field }) => (
          <SliderField
            label={inline ? "Top P" : "TopP"}
            name={field.name}
            min={0}
            max={1.2}
            step={0.1}
            disabled={readOnly}
            {...sliderLayout}
          />
        )}
      />

      {showJsonOutput && (
        <SwitchField
          size="sm"
          name={fieldNames.is_json_output}
          label="Is JSON output"
          description="Output results in JSON format."
          disabled={readOnly}
        />
      )}

      <InputField
        name={fieldNames.max_output_tokens}
        type="number"
        label={inline ? "Max output tokens" : "Max output token"}
        fieldSize="sm"
        description="Maximum number of tokens the model may generate in its reply. Leave empty to use the model default; values must be greater than 0 (0 is invalid)."
        disabled={readOnly}
      />

      <SelectField
        size="sm"
        name={fieldNames.reasoning_effort}
        selectOptions={[
          { value: "low", label: "Low" },
          { value: "medium", label: "Medium" },
          { value: "high", label: "High" },
        ]}
        label="Reasoning effort"
        description="Controls how much internal reasoning the model performs before answering. Higher effort can improve accuracy on complex tasks at the cost of speed and tokens. Not supported by all models."
        disabled={readOnly}
      />
    </>
  );

  const isVoiceLlm = name === "__ModelConfig__Voice";
  const isVoiceRealtime = name === "__ModelConfig__RealtimeVoice";
  const groupName = isStt
    ? "Speech to Text"
    : isTts
      ? "Text to Speech"
      : isVoiceLlm
        ? "LLM"
        : isVoiceRealtime
          ? "Realtime Model"
          : undefined;
  const showInlineVoiceConfig = (isTts || isRealtime) && !hideVoiceConfig;
  const voiceConfigName = isRealtime
    ? "__VoiceConfig__TextToSpeech"
    : name.replace("__ModelConfig__", "__VoiceConfig__");

  const content = (
    <div className="w-full space-y-3.5">
      {!hideByok && (
        <div
          className={cn(
            "flex flex-row items-center justify-between",
            inline
              ? "gap-4 rounded-md border border-line px-3 py-2"
              : "gap-8 rounded-lg border p-2.5 pt-1.5",
          )}
        >
          <div className={cn(!inline && "space-y-0.5")}>
            <p
              className={cn(
                "font-medium",
                inline ? "text-[13px]/[18px] text-ink" : "text-xs leading-none",
              )}
            >
              Bring your own API key
            </p>
            <p className={cn("text-muted-foreground", inline ? "text-hint" : "text-2xs")}>
              Use your own provider API key instead of platform-hosted models.
            </p>
          </div>
          <Switch
            size="sm"
            aria-label="Bring your own API key"
            checked={showByok}
            disabled={readOnly}
            onCheckedChange={(checked) => {
              if (readOnly) return;
              setByokView(checked);
              setValue(fieldNames.credential_name, "", { shouldDirty: true });
              setValue(fieldNames.model, "", { shouldDirty: true });
            }}
          />
        </div>
      )}

      <div className={inline ? "grid gap-3 lg:grid-cols-2" : "space-y-3.5"}>
        {inline ? (
          <FormField
            name={fieldNames.model}
            control={control}
            render={({ fieldState }) => (
              <FormItem size="sm">
                <FormLabelExt size="sm" label="Model" disabled={isProviderPickerDisabled} />
                <FormControl>
                  <ModelPicker
                    variant="field"
                    groups={modelPickerGroups}
                    value={selectedModelKey}
                    onChange={pickModel}
                    allowAuto={false}
                    renderIcon={(icon, className) => (
                      <img src={icon} alt="" className={cn(className, BUNDLED_ICON_DARK_CLASS)} />
                    )}
                    disabled={readOnly || !isInitialized || isProviderPickerDisabled}
                    placeholder={isLoading ? "Loading models..." : "Select a model"}
                    ariaLabel="Model"
                    invalid={Boolean(fieldState.error)}
                  />
                </FormControl>
                <FormMessage size="sm" />
              </FormItem>
            )}
          />
        ) : (
          <>
            <div className="flex items-end gap-2">
              {providerIcon && (
                <img
                  src={basePath + providerIcon}
                  alt=""
                  className={cn("mb-1 h-5 w-5 shrink-0", BUNDLED_ICON_DARK_CLASS)}
                />
              )}
              <div className="flex-grow">
                <SelectField
                  size="sm"
                  name={fieldNames.provider}
                  selectOptions={filteredProviders}
                  label="Model provider"
                  disabled={readOnly || isProviderPickerDisabled}
                />
              </div>
            </div>
            <SearchableSelectField
              size="sm"
              name={fieldNames.model}
              selectOptions={modelSelectOptions}
              label="Model"
              primaryText="Models"
              placeholder={providerValue ? undefined : "Pick a provider first"}
              isLoading={isLoading}
              disabled={
                readOnly ||
                !isInitialized ||
                !providerValue ||
                (isSpeechSpecialty && !hasEnabledSpeechModels)
              }
            />
          </>
        )}

        {showByok && currentProviderHasEnabledModels && (
          <VaultCredentialSelectField
            name={fieldNames.credential_name}
            size="sm"
            className={inline ? "h-8" : undefined}
            label={inline ? "Credential" : `${currentProviderLabel ?? ""} Credentials`}
            modelProvider={providerValue}
            disabled={readOnly || !modelField.value}
          />
        )}
      </div>

      {showByok && isLoading && (
        <p className="text-xs text-muted-foreground">Loading model providers...</p>
      )}

      {showByok && isError && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-destructive">
          The models enabled for this tenant could not be loaded.
          <Button
            type="button"
            variant="outline"
            size="xs"
            onClick={() => void refetchEnabledModels()}
          >
            Retry
          </Button>
        </div>
      )}

      {isSpeechSpecialty &&
        showByok &&
        isInitialized &&
        !isLoading &&
        !isError &&
        !hasEnabledModelsForSpecialty && (
          <p className="text-xs text-muted-foreground">
            No {isStt ? "speech-to-text" : "text-to-speech"} models are enabled for this tenant.
            Enable one under{" "}
            <a
              href={modelProvidersHref}
              target="_blank"
              rel="noreferrer"
              className="underline underline-offset-2"
            >
              Tenant Admin → Models
            </a>
            .
          </p>
        )}

      {isImage &&
        showByok &&
        isInitialized &&
        !isLoading &&
        !isError &&
        !hasEnabledModelsForSpecialty && (
          <p className="text-xs text-muted-foreground">
            {isAnalyse
              ? "No text or image models are enabled for this tenant. Enable one under"
              : "No image generation or editing models are enabled for this tenant. Enable one under"}{" "}
            <a
              href={modelProvidersHref}
              target="_blank"
              rel="noreferrer"
              className="underline underline-offset-2"
            >
              Tenant Admin → Models
            </a>
            .
          </p>
        )}

      {isRealtime &&
        showByok &&
        isInitialized &&
        !isLoading &&
        !isError &&
        !hasEnabledModelsForSpecialty && (
          <p className="text-xs text-muted-foreground">
            {elevenLabsRealtimeHint ?? (
              <>
                No realtime models are enabled for this tenant. Enable one under{" "}
                <a
                  href={modelProvidersHref}
                  target="_blank"
                  rel="noreferrer"
                  className="underline underline-offset-2"
                >
                  Tenant Admin → Models
                </a>
                .
              </>
            )}
          </p>
        )}

      {isRealtime &&
        showByok &&
        isInitialized &&
        !!providerValue &&
        !isExecutableRealtimeProvider(providerValue) && (
          <p className="text-xs text-destructive">
            {`${currentProviderLabel ?? providerValue} is not supported for realtime voice. Select a supported realtime provider before publishing.`}
          </p>
        )}

      {enableModelSetup &&
        (inline ? (
          <fieldset className="rounded-md bg-sunken/60 p-3">
            <legend className="float-left mb-2 w-full font-mono text-label uppercase text-muted-foreground">
              Response
            </legend>
            <div className="clear-both grid gap-3 lg:grid-cols-2">{modelAdvancedSettings}</div>
          </fieldset>
        ) : (
          <div className="space-y-3.5">{modelAdvancedSettings}</div>
        ))}

      {!hideVoiceConfig && currentModel?.voices?.length ? (
        <SelectField
          size="sm"
          name={fieldNames.voice}
          selectOptions={currentModel.voices}
          label="Voice"
          disabled={readOnly}
        />
      ) : null}

      {showInlineVoiceConfig && (
        <VoiceConfigField
          name={voiceConfigName}
          providerPath={fieldNames.provider}
          modelPath={fieldNames.model}
          credentialPath={fieldNames.credential_name}
          capability={isRealtime ? "realtime" : "tts"}
        />
      )}
    </div>
  );

  return groupName && !hideGroup ? (
    <GroupedFieldsWrapper groupName={groupName}>{content}</GroupedFieldsWrapper>
  ) : (
    content
  );
};

ModelConfigField.displayName = "ModelConfigField";

export { ModelConfigField, type ModelConfigFieldProps };
