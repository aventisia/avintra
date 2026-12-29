import { ModelCapabilityEnum } from "@avplatform/ui/enums";
import { SelectField } from "@avplatform/ui/form";
import { useFormContext } from "react-hook-form";

import { SliderField } from "@/components/Slider/SliderField";
import {
  type VoiceCatalogCapability,
  VoiceCatalogErrorAlert,
  VoiceCatalogStatusMessage,
  useFetchTenantEnabledModels,
  useVoiceCatalog,
} from "@/features/dynamic-config-panel";

import { VOICE_OUTPUT_FIELDS } from "../constants/voice-builder.constant";
import { useVoiceOutputReset } from "../hooks/useVoiceOutputReset.hook";
import type { VoiceEngineMode } from "../types/voice-builder.type";
import { VoicePickerField, type VoicePreviewRequest } from "./VoicePickerField";

type VoiceOutputFieldsProps = {
  mode: VoiceEngineMode;
  provider?: string;
  model?: string;
  capability: VoiceCatalogCapability;
  credentialName?: string;
  showPreview?: boolean;
  emptyMessage: string;
};

export const VoiceOutputFields = ({
  mode,
  provider,
  model,
  capability,
  credentialName,
  showPreview = true,
  emptyMessage,
}: VoiceOutputFieldsProps) => {
  const { watch, formState } = useFormContext();
  const readOnly = formState.disabled;
  const fields = VOICE_OUTPUT_FIELDS[mode];
  const language = watch(fields.language) as string | undefined;
  const selectedVoice = watch(fields.voice) as string | undefined;
  const pronunciations = watch("__Pronunciation__Voice") as unknown;
  // IMPORTANT NOTE: the attached credential alone decides BYOK, so a blank or whitespace name is the platform path.
  const activeCredential = String(credentialName ?? "").trim() || undefined;
  const catalog = useVoiceCatalog({
    provider,
    model,
    capability,
    credentialName: activeCredential,
    language,
  });
  const { data: enabledModels, isSuccess: isEnabledModelsLoaded } = useFetchTenantEnabledModels(
    capability === "realtime" ? ModelCapabilityEnum.Realtime : ModelCapabilityEnum.Tts,
    true,
  );
  const preview: VoicePreviewRequest = {
    provider,
    model,
    speed: watch(fields.speed) as number | undefined,
    credentialName: activeCredential,
    pronunciations:
      watch("__PronunciationEnabled__Voice") !== false && Array.isArray(pronunciations)
        ? pronunciations
        : [],
  };
  const clearedNote = useVoiceOutputReset({
    mode,
    provider,
    model,
    language: language ?? "",
    credential: activeCredential,
    voice: selectedVoice ?? "",
    languages: catalog.languages,
    voices: catalog.voices,
    languagesReady: catalog.languagesReady,
    voicesReady: catalog.voicesReady,
    isDirty: formState.isDirty,
  });

  const hasNoEnabledModels = isEnabledModelsLoaded && (enabledModels?.data?.length ?? 0) === 0;
  const note = clearedNote ? (
    <p className="text-hint text-muted-foreground">{clearedNote}</p>
  ) : null;

  // IMPORTANT NOTE: the model field above already explains that no models are enabled, so this
  // stays empty rather than adding a second empty message.
  if (hasNoEnabledModels) return null;

  if (!provider || !model) {
    return (
      <div className="space-y-2">
        <VoiceCatalogStatusMessage>{emptyMessage}</VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  if (catalog.needsCredential) {
    return (
      <div className="space-y-2">
        <VoiceCatalogStatusMessage>
          Pick the credential this model uses to load its account voices.
        </VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  if (catalog.tenantMissing) {
    return (
      <div className="space-y-2">
        <VoiceCatalogStatusMessage tone="bad">
          Tenant context is unavailable, so voices cannot be loaded.
        </VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  if (catalog.languagesError) {
    return (
      <div className="space-y-2">
        <VoiceCatalogErrorAlert error={catalog.languagesError} onRetry={catalog.retryLanguages} />
        {note}
      </div>
    );
  }

  if (!catalog.languagesReady) {
    return (
      <div className="space-y-2">
        <VoiceCatalogStatusMessage>Loading languages…</VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  if (catalog.languages.length === 0) {
    return (
      <div className="space-y-2">
        <VoiceCatalogStatusMessage>
          No languages are offered for this model.
        </VoiceCatalogStatusMessage>
        {note}
      </div>
    );
  }

  const voicePickerDisabled = !catalog.voicesReady || catalog.voices.length === 0;
  const hasNoVoices = catalog.voicesReady && catalog.voices.length === 0;
  const voicePlaceholder = !catalog.selectedLanguage
    ? "Pick a language"
    : hasNoVoices
      ? "No voices available"
      : "Pick a voice";

  return (
    <div className="space-y-2">
      <div className="grid items-start gap-3 lg:grid-cols-2 2xl:grid-cols-3">
        <SelectField
          size="sm"
          className="h-8"
          name={fields.language}
          selectOptions={catalog.languages}
          label="Voice language"
          placeholder="Select a language"
          description="Only helps you choose a voice. It does not set the language of the call."
          disabled={readOnly}
        />
        <div className="space-y-1.5">
          <VoicePickerField
            name={fields.voice}
            voices={catalog.voices}
            preview={showPreview ? preview : undefined}
            disabled={voicePickerDisabled || readOnly}
            placeholder={voicePlaceholder}
          />
          {!catalog.selectedLanguage || !catalog.isLanguageOffered ? (
            <p className="text-hint text-muted-foreground">Pick a language to see its voices.</p>
          ) : catalog.voicesError ? (
            <VoiceCatalogErrorAlert error={catalog.voicesError} onRetry={catalog.retryVoices} />
          ) : catalog.isVoicesLoading ? (
            <VoiceCatalogStatusMessage>Loading voices…</VoiceCatalogStatusMessage>
          ) : catalog.voicesReady && catalog.voices.length === 0 ? (
            <VoiceCatalogStatusMessage>
              No voices are offered for this language.
            </VoiceCatalogStatusMessage>
          ) : null}
        </div>
        {mode === "realtime" && provider === "googlegemini" ? null : (
          <SliderField
            size="sm"
            name={fields.speed}
            label="Speed"
            min={0.7}
            max={1.2}
            step={0.1}
            disabled={readOnly}
            formatValue={(value) => `${value.toFixed(1)}×`}
          />
        )}
      </div>
      {note}
    </div>
  );
};
