import { Switch } from "@avplatform/ui";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import {
  BrainIcon,
  EarIcon,
  LightningIcon,
  SpeakerHighIcon,
  TimerIcon,
  WaveformIcon,
} from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { useController, useFormContext } from "react-hook-form";

import {
  ConfigFieldCard,
  ModelConfigField,
  VoicePronunciationTab,
} from "@/features/dynamic-config-panel";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import type { VoiceRealtimeModelConfig } from "../types/voice-builder.type";
import { getEngineStepReadiness, isRealtimeReady } from "../utils/voice-builder.util";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceEngineModePicker } from "./VoiceEngineModePicker";
import { VoiceOutputFields } from "./VoiceOutputFields";
import { VoiceStage } from "./VoiceStage";
import { VoiceTtsSection } from "./VoiceTtsSection";

const NOISE_CANCELLATION_HINTS: Record<string, string> = {
  none: "Send the caller's microphone as it is.",
  auto: "The caller's browser reduces steady noise, such as a fan. It does not remove voices, videos, or music.",
  standard:
    "The server keeps the loudest voice near the microphone, after about 5 seconds of speech. Phone calls are not filtered.",
};

type VoiceEngineSectionProps = {
  /** Renders a model picker without its group frame, with its pickers side by side. */
  renderModelField: (name: string) => ReactNode;
};

/** Engine tab: the engine choice, then each stage of the call on a pipeline rail. */
export const VoiceEngineSection = ({ renderModelField }: VoiceEngineSectionProps) => {
  const { watch, setValue, formState } = useFormContext();
  const readOnly = formState.disabled;
  const values = watch();
  const engineMode = (values[VOICE_FIELDS.engineMode] as string | undefined) ?? "pipeline";
  const steps = getEngineStepReadiness(values);
  const realtime =
    (values[VOICE_FIELDS.realtimeModel] as VoiceRealtimeModelConfig | undefined) ?? {};

  return (
    <VoiceBuilderSection
      id="engine"
      intro={
        <VoiceEngineModePicker
          value={engineMode}
          disabled={readOnly}
          onChange={(value) => {
            if (readOnly) return;
            setValue(VOICE_FIELDS.engineMode, value, { shouldDirty: true });
          }}
        />
      }
    >
      <ol aria-label="Call stages" className="pt-1">
        {engineMode === "realtime" ? (
          <VoiceStage
            Icon={LightningIcon}
            tone="teal"
            role="All in one"
            title="Realtime model"
            description="One model listens, thinks, and speaks, so replies come back faster."
            mark={isRealtimeReady(values) ? "ready" : "todo"}
          >
            <div className="space-y-3">
              <ModelConfigField
                name={VOICE_FIELDS.realtimeModel}
                showJsonOutput={false}
                hideByok
                hideVoiceConfig
                hideGroup
                inline
              />
              <VoiceOutputFields
                mode="realtime"
                provider={realtime.provider}
                model={realtime.model}
                capability="realtime"
                credentialName={realtime.credential_name}
                showPreview={false}
                emptyMessage="Pick a supported realtime model above to see its voices."
              />
            </div>
          </VoiceStage>
        ) : (
          <>
            <VoiceStage
              Icon={EarIcon}
              tone="sky"
              role="Hears"
              title="Speech-to-text"
              description="Turns what the caller says into text."
              hasNext
              mark={steps.speechToText ? "ready" : "todo"}
            >
              {renderModelField(VOICE_FIELDS.speechToText)}
            </VoiceStage>
            <VoiceStage
              Icon={BrainIcon}
              tone="primary"
              role="Thinks"
              title="Language model"
              description="Reads the transcript and writes the reply."
              hasNext
              mark={steps.languageModel ? "ready" : "todo"}
            >
              {renderModelField(VOICE_FIELDS.languageModel)}
            </VoiceStage>
            <VoiceStage
              Icon={SpeakerHighIcon}
              tone="magenta"
              role="Speaks"
              title="Text-to-speech"
              description="Reads the reply aloud in the voice you pick."
              mark={steps.voice ? "ready" : "todo"}
            >
              <VoiceTtsSection />
            </VoiceStage>
          </>
        )}
      </ol>
      <VoicePronunciationTab />
      <NoiseCancellationCard />
      {engineMode === "realtime" ? null : <PreemptiveGenerationCard />}
    </VoiceBuilderSection>
  );
};

const NoiseCancellationCard = () => {
  const { field } = useController({ name: VOICE_FIELDS.noiseCancellation });
  const mode = NOISE_CANCELLATION_HINTS[field.value as string] ? (field.value as string) : "none";

  return (
    <ConfigFieldCard
      Icon={WaveformIcon}
      tone="teal"
      label="Filters"
      title="Noise cancellation"
      description={NOISE_CANCELLATION_HINTS[mode]}
      aside={
        <Select
          value={mode}
          onValueChange={(value) => {
            if (field.disabled) return;
            field.onChange(value);
          }}
        >
          <SelectTrigger
            size="sm"
            className="w-32"
            aria-label="Noise cancellation"
            disabled={field.disabled}
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="none">None</SelectItem>
            <SelectItem value="auto">Auto</SelectItem>
            <SelectItem value="standard">Standard</SelectItem>
          </SelectContent>
        </Select>
      }
    />
  );
};

const PreemptiveGenerationCard = () => {
  const { field } = useController({ name: VOICE_FIELDS.preemptiveGeneration });

  return (
    <ConfigFieldCard
      Icon={TimerIcon}
      tone="sky"
      label="Turns"
      title="Preemptive generation"
      description="Pipeline only: start replying before the caller finishes speaking, for faster responses."
      aside={
        <Switch
          size="sm"
          checked={field.value === true}
          onCheckedChange={(checked) => {
            if (field.disabled) return;
            field.onChange(checked);
          }}
          disabled={field.disabled}
          aria-label="Enable preemptive generation"
        />
      }
    />
  );
};
