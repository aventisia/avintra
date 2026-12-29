import { buttonVariants } from "@avplatform/ui/buttons";
import { SelectField } from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import { Popover, PopoverContent, PopoverTrigger } from "@avplatform/ui/popover";
import { PlayIcon, SlidersHorizontalIcon, StopIcon } from "@phosphor-icons/react";
import { useMemo } from "react";
import { Controller, useController, useFormContext } from "react-hook-form";

import { SliderField } from "@/components/Slider/SliderField";
import { VOICE_AGENT_NODE_NAME } from "@/features/react-flow/utils/voice-agent-graph.util";
import { SearchableSelectField } from "@/react-toolkit/ui/searchable-select/SearchableSelectField";

import {
  VoiceCatalogErrorAlert,
  VoiceCatalogStatusMessage,
} from "../../components/fields-for-form/VoiceCatalogFeedback";
import type { VoiceCatalogCapability } from "../../dtos/voice-catalog.dto";
import { useVoiceCatalog } from "../../hooks/useVoiceCatalog.hook";
import { useVoicePreview } from "../../hooks/useVoicePreview.hook";
import { useVoiceSelectionReset } from "../../hooks/useVoiceSelectionReset.hook";
import { useDynamicConfigPanelStore } from "../../stores/dcp-store";

const LEGACY_TTS_NODE_NAME = "CreateTTSAIAgent";

export type VoiceConfigFieldProps = {
  /** The base name of the form field */
  name: string;
  /** Form path of the provider this field watches. */
  providerPath?: string;
  /** Form path of the model this field watches. */
  modelPath?: string;
  /** Form path of the BYOK credential name this field watches. */
  credentialPath?: string;
  /** Voice capability of the selected model. */
  capability?: VoiceCatalogCapability;
};

const VoiceConfigField = ({
  name,
  providerPath = "__ModelConfig__TextToSpeech.provider",
  modelPath,
  credentialPath,
  capability = "tts",
}: VoiceConfigFieldProps) => {
  const { control, watch, formState } = useFormContext();
  const nodeName = useDynamicConfigPanelStore((state) => state.nodeData?.name);
  const isVoiceNode = nodeName === VOICE_AGENT_NODE_NAME || nodeName === LEGACY_TTS_NODE_NAME;

  const fieldNames = useMemo(
    () =>
      ({
        provider: providerPath,
        model: modelPath ?? "__ModelConfig__TextToSpeech.model",
        credential: credentialPath,
        language: `${name}.language`,
        voice: `${name}.voice`,
        speed: `${name}.speed`,
      }) as const,
    [name, providerPath, modelPath, credentialPath],
  );

  const providerValue = watch(fieldNames.provider) as string | undefined;
  const modelValue = watch(fieldNames.model) as string | undefined;
  const credentialValue = fieldNames.credential
    ? (watch(fieldNames.credential) as string | undefined)
    : undefined;
  const languageValue = watch(fieldNames.language) as string | undefined;
  const voiceValue = watch(fieldNames.voice) as string | undefined;
  const speedValue = watch(fieldNames.speed) as number | undefined;
  const pronunciationValue = watch("__Pronunciation__Voice");
  const pronunciationEnabled = watch("__PronunciationEnabled__Voice");
  // IMPORTANT NOTE: the attached credential alone decides BYOK, so a blank or whitespace name is the platform path.
  const activeCredential =
    typeof credentialValue === "string" && credentialValue.trim()
      ? credentialValue.trim()
      : undefined;

  const { field: speedField } = useController({
    name: fieldNames.speed,
    control,
  });

  const catalog = useVoiceCatalog({
    provider: providerValue,
    model: modelValue,
    capability,
    credentialName: activeCredential,
    language: languageValue,
    enabled: isVoiceNode,
  });

  const voices = catalog.voices;
  const sample = voices.find((voice) => voice.value === voiceValue)?.sample ?? null;

  const voicePreview = useVoicePreview({
    provider: providerValue,
    model: modelValue,
    voice: voiceValue,
    sample,
    speed: speedValue,
    credentialName: activeCredential,
    pronunciations:
      pronunciationEnabled === false
        ? []
        : Array.isArray(pronunciationValue)
          ? (pronunciationValue as Array<{ term: string; pronunciation: string }>)
          : [],
  });

  const clearedNote = useVoiceSelectionReset({
    fields: { language: fieldNames.language, voice: fieldNames.voice },
    provider: providerValue,
    model: modelValue,
    credential: activeCredential,
    language: languageValue ?? "",
    voice: voiceValue ?? "",
    languages: catalog.languages,
    voices,
    languagesReady: catalog.languagesReady,
    voicesReady: catalog.voicesReady,
    isDirty: formState.isDirty,
  });

  if (!isVoiceNode) {
    return null;
  }

  const note = clearedNote ? (
    <p className="text-hint text-muted-foreground">{clearedNote}</p>
  ) : null;

  if (!providerValue || !modelValue) {
    return note;
  }

  if (catalog.needsCredential) {
    return (
      <div className="w-full space-y-2">
        <VoiceCatalogStatusMessage>
          Pick the credential this model uses to load its account voices.
        </VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  if (catalog.tenantMissing) {
    return (
      <div className="w-full space-y-2">
        <VoiceCatalogStatusMessage tone="bad">
          Tenant context is unavailable, so voices cannot be loaded.
        </VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  if (catalog.languagesError) {
    return (
      <div className="w-full space-y-2">
        <VoiceCatalogErrorAlert error={catalog.languagesError} onRetry={catalog.retryLanguages} />
        {note}
      </div>
    );
  }

  if (!catalog.languagesReady) {
    return (
      <div className="w-full space-y-2">
        <VoiceCatalogStatusMessage>Loading languages…</VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  if (catalog.languages.length === 0) {
    return (
      <div className="w-full space-y-2">
        <VoiceCatalogStatusMessage>
          No languages are offered for this model.
        </VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  const voicePickerDisabled = !catalog.voicesReady || voices.length === 0;
  const hasNoVoices = catalog.voicesReady && voices.length === 0;
  const voicePlaceholder = !catalog.selectedLanguage
    ? "Pick a language first"
    : hasNoVoices
      ? "No voices available"
      : "Select voice";

  return (
    <div className="w-full space-y-3.5">
      <SelectField
        size="sm"
        name={fieldNames.language}
        selectOptions={catalog.languages}
        label="Language"
        placeholder="Select a language"
        disabled={formState.disabled}
      />

      <div className="flex items-end gap-1">
        <div className="flex-grow">
          <SearchableSelectField
            size="sm"
            name={fieldNames.voice}
            selectOptions={voices}
            label="Voice"
            primaryText="Voices"
            placeholder={voicePlaceholder}
            isLoading={catalog.isVoicesLoading}
            disabled={formState.disabled || voicePickerDisabled}
          />
        </div>

        <Popover>
          <PopoverTrigger
            disabled={formState.disabled}
            className={cn(buttonVariants({ size: "icon8", variant: "outline" }))}
          >
            <SlidersHorizontalIcon className="h-3 w-3" />
          </PopoverTrigger>

          <PopoverContent className="mr-6 w-[25rem] space-y-3.5 p-2">
            <Controller
              {...speedField}
              render={({ field }) => (
                <SliderField
                  label="Speed"
                  name={field.name}
                  min={0.7}
                  max={1.2}
                  step={0.1}
                  disabled={formState.disabled}
                />
              )}
            />
          </PopoverContent>
        </Popover>

        <button
          type="button"
          aria-label={
            voicePreview.isPreviewing
              ? "Stop voice preview"
              : voicePreview.canPreview
                ? "Preview voice"
                : `Preview voice — ${
                    voicePreview.isSupported
                      ? "pick a model first"
                      : "not supported for this provider"
                  }`
          }
          disabled={formState.disabled || (!voicePreview.canPreview && !voicePreview.isPreviewing)}
          onClick={() =>
            voicePreview.isPreviewing ? voicePreview.stopPreview() : voicePreview.playPreview()
          }
          className={cn(buttonVariants({ size: "icon8", variant: "outline" }))}
        >
          {voicePreview.isPreviewing ? (
            <StopIcon className="h-3 w-3" weight="fill" />
          ) : (
            <PlayIcon className="h-3 w-3" />
          )}
        </button>
      </div>

      {!catalog.selectedLanguage || !catalog.isLanguageOffered ? (
        <p className="text-hint text-muted-foreground">Pick a language to load its voices.</p>
      ) : catalog.voicesError ? (
        <VoiceCatalogErrorAlert error={catalog.voicesError} onRetry={catalog.retryVoices} />
      ) : catalog.isVoicesLoading ? (
        <VoiceCatalogStatusMessage>Loading voices…</VoiceCatalogStatusMessage>
      ) : catalog.voicesReady && voices.length === 0 ? (
        <VoiceCatalogStatusMessage>
          No voices are offered for this language.
        </VoiceCatalogStatusMessage>
      ) : null}

      {!voicePreview.isSupported ? (
        <p className="text-hint text-muted-foreground">Preview not supported for this provider.</p>
      ) : null}

      {voicePreview.error ? (
        <p role="alert" className="text-hint text-bad">
          {voicePreview.error}
        </p>
      ) : null}

      {note}
    </div>
  );
};

VoiceConfigField.displayName = "VoiceConfigField";

export { VoiceConfigField };
