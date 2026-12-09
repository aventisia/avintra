import { Switch } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import { RecordIcon, ShieldCheckIcon } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { useFormContext, useWatch } from "react-hook-form";

import { ConfigFieldCard, GroupedFieldsWrapper } from "@/features/dynamic-config-panel";
import {
  hasRedactionModel,
  redactionCategoryCount,
} from "@/utils/voice-redaction/voice-redaction.util";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceTabHeading } from "./VoiceTabHeading";

type VoicePrivacySectionProps = {
  /** Renders a node config field. */
  renderField: (name: string, disabled?: boolean) => ReactNode;
  /** Renders the redaction model picker with its pickers side by side. */
  renderModelField: (name: string) => ReactNode;
};

/** Privacy tab: call recording consent and personal-data redaction. */
export const VoicePrivacySection = ({
  renderField,
  renderModelField,
}: VoicePrivacySectionProps) => {
  const { setValue } = useFormContext();
  const [callRecording, categories, transcriptRedaction, recordingRedaction, redactionModel] =
    useWatch({
      name: [
        VOICE_FIELDS.callRecording,
        VOICE_FIELDS.redactionCategories,
        VOICE_FIELDS.redactionTranscriptEnabled,
        VOICE_FIELDS.redactionRecordingEnabled,
        VOICE_FIELDS.redactionModel,
      ],
    });

  const categoryCount = redactionCategoryCount(categories);
  const redactionEnabled = transcriptRedaction === true || recordingRedaction === true;
  const modelReady = hasRedactionModel(redactionModel);

  const setOptions = { shouldDirty: true, shouldValidate: true };

  const setRedactionEnabled = (enabled: boolean) => {
    setValue(VOICE_FIELDS.redactionTranscriptEnabled, enabled, setOptions);
    setValue(VOICE_FIELDS.redactionRecordingEnabled, enabled, setOptions);
  };

  const setCallRecording = (enabled: boolean) => {
    setValue(VOICE_FIELDS.callRecording, enabled, setOptions);
    if (enabled && redactionEnabled)
      setValue(VOICE_FIELDS.redactionRecordingEnabled, true, setOptions);
  };

  const redactionStatus = !redactionEnabled
    ? "Off"
    : categoryCount > 0
      ? `${categoryCount} ${categoryCount === 1 ? "category" : "categories"}`
      : "No categories";

  return (
    <VoiceBuilderSection
      id="privacy"
      intro={
        <div className="space-y-1">
          <VoiceTabHeading label="Privacy" title="What the agent records and removes" />
          <p className="text-hint text-muted-foreground">
            Recording and redaction apply to saved data only; the live call keeps the real values.
          </p>
        </div>
      }
    >
      <ConfigFieldCard
        Icon={RecordIcon}
        tone="magenta"
        label="Records"
        title="Call recording"
        description="Store call audio with the conversation. Follows history retention; only the owner can download."
        aside={
          <span className="flex shrink-0 items-center gap-2.5">
            <PrivacyStatus
              label={callRecording ? "On" : "Off"}
              tone={callRecording ? "on" : "off"}
            />
            <Switch
              size="sm"
              checked={callRecording === true}
              onCheckedChange={setCallRecording}
              aria-label="Enable call recording"
            />
          </span>
        }
      >
        <div className={cn("space-y-3", !callRecording && "hidden")}>
          {renderField(VOICE_FIELDS.callRecordingConsentRequired)}
        </div>
      </ConfigFieldCard>

      <ConfigFieldCard
        Icon={ShieldCheckIcon}
        tone="teal"
        label="Removes"
        title="Personal data redaction"
        description="Replace personal data in saved transcripts, chat history, tool calls, and webhooks, and mute it in saved recordings. Live conversations keep the real values."
        aside={
          <span className="flex shrink-0 items-center gap-2.5">
            <PrivacyStatus
              label={redactionStatus}
              tone={!redactionEnabled ? "off" : categoryCount === 0 || !modelReady ? "warn" : "on"}
            />
            <Switch
              size="sm"
              checked={redactionEnabled}
              onCheckedChange={setRedactionEnabled}
              aria-label="Enable personal data redaction"
            />
          </span>
        }
      >
        <div className={cn("space-y-4", !redactionEnabled && "hidden")}>
          <GroupedFieldsWrapper groupName="Saved transcripts">
            {renderField(VOICE_FIELDS.redactionTranscriptEnabled)}
          </GroupedFieldsWrapper>

          <GroupedFieldsWrapper groupName="Saved recordings">
            {renderField(VOICE_FIELDS.redactionRecordingEnabled, !callRecording)}
            {!callRecording && (
              <p className="text-hint text-muted-foreground">
                Turn on call recording to mute personal data in saved recordings.
              </p>
            )}
          </GroupedFieldsWrapper>

          <div className="space-y-2">
            <p className="text-hint text-muted-foreground">
              An AI model detects every configured category. Pick the provider, model, and
              credential it uses; platform credentials are used when none is set.
            </p>
            {renderModelField(VOICE_FIELDS.redactionModel)}
          </div>

          {renderField(VOICE_FIELDS.redactionCategories)}

          {categoryCount === 0 && (
            <p className="rounded-md border border-warn/40 bg-warn/5 px-3 py-2 text-hint text-warn-foreground">
              Add at least one category. Nothing will be redacted without a category.
            </p>
          )}

          {categoryCount > 0 && !modelReady && (
            <p className="rounded-md border border-warn/40 bg-warn/5 px-3 py-2 text-hint text-warn-foreground">
              Pick an AI redaction model. Redaction cannot be published without one.
            </p>
          )}
        </div>
      </ConfigFieldCard>
    </VoiceBuilderSection>
  );
};

const STATUS_TONES = {
  on: "border-[color-mix(in_srgb,var(--primary-base)_30%,transparent)] text-primary-text",
  off: "border-line text-muted-foreground",
  warn: "border-warn/40 text-warn",
} as const;

const PrivacyStatus = ({ label, tone }: { label: string; tone: keyof typeof STATUS_TONES }) => (
  <span
    className={cn(
      "flex h-6 shrink-0 items-center rounded-sm border px-2 font-mono text-label uppercase",
      STATUS_TONES[tone],
    )}
  >
    {label}
  </span>
);
