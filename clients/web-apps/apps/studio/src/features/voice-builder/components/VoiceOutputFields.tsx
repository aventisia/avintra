import { Button } from "@avplatform/ui/buttons";
import { ModelCapabilityEnum } from "@avplatform/ui/enums";
import { SelectField } from "@avplatform/ui/form";
import { useFormContext } from "react-hook-form";

import { SliderField } from "@/components/Slider/SliderField";
import {
  type VoiceCatalogCapability,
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
  const { providerData, isLoading, isReady, isError, isFallback, retry } = useVoiceCatalog({
    provider,
    model,
    capability,
    credentialName: activeCredential,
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

  // IMPORTANT NOTE: the provider-level fallback list is stale for newer voices, so a saved voice
  // is validated only against the selected model's loaded catalog. The catalog is credential-scoped
  // when a credential is attached (a BYOK account lists its own voices) and platform-scoped otherwise.
  const isCatalogReady = isReady && !isError && Boolean(model);
  const clearedNote = useVoiceOutputReset({
    mode,
    provider,
    model,
    language,
    credential: activeCredential,
    voice: selectedVoice,
    providerData,
    isCatalogReady,
  });

  const hasNoEnabledModels = isEnabledModelsLoaded && (enabledModels?.data?.length ?? 0) === 0;
  const retryButton = (
    <Button type="button" variant="outline" size="xs" onClick={retry}>
      Retry
    </Button>
  );

  // IMPORTANT NOTE: the model field above already explains that no models are enabled, so this
  // stays empty rather than adding a second empty message.
  if (hasNoEnabledModels) return null;

  if (isError && providerData.voices.length === 0 && providerData.languages.length === 0) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center gap-2 rounded-lg bg-sunken px-3 py-2 text-hint text-bad"
      >
        Voices for this model could not be loaded.
        {retryButton}
      </div>
    );
  }

  if (isLoading) {
    return (
      <p role="status" className="rounded-lg bg-sunken px-3 py-2 text-hint text-muted-foreground">
        Loading voices…
      </p>
    );
  }

  if (!providerData.voices.length) {
    return (
      <div className="space-y-2">
        <p className="rounded-lg bg-sunken px-3 py-2 text-hint text-muted-foreground">
          {emptyMessage}
        </p>
        {clearedNote ? <p className="text-hint text-muted-foreground">{clearedNote}</p> : null}
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {mode === "realtime" && provider && model && !activeCredential ? (
        <p className="rounded-lg bg-sunken px-3 py-2 text-hint text-muted-foreground">
          Pick the credential this model uses to load its account voices.
        </p>
      ) : null}
      {isFallback ? (
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-sunken px-3 py-2 text-hint text-muted-foreground">
          {isError
            ? "Live voices could not be loaded, so this is a saved list that may be out of date."
            : "This is a saved voice list that may be out of date."}
          {isError ? retryButton : null}
        </div>
      ) : null}
      <div className="grid items-start gap-3 lg:grid-cols-2 2xl:grid-cols-3">
        <SelectField
          size="sm"
          className="h-8"
          name={fields.language}
          selectOptions={providerData.languages}
          label="Voice language"
          description="Only helps you choose a voice. It does not set the language of the call."
          disabled={readOnly}
        />
        <VoicePickerField
          name={fields.voice}
          voices={providerData.voices}
          preview={showPreview ? preview : undefined}
          disabled={readOnly}
        />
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
      {clearedNote ? <p className="text-hint text-muted-foreground">{clearedNote}</p> : null}
    </div>
  );
};
