import type { ReactNode } from "react";
import { useWatch } from "react-hook-form";

import { redactionCategoryCount } from "@/utils/voice-redaction/voice-redaction.util";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceTabHeading } from "./VoiceTabHeading";

type VoicePrivacySectionProps = {
  /** Renders a node config field. */
  renderField: (name: string, disabled?: boolean) => ReactNode;
};

/** Privacy tab: call recording consent and personal-data redaction. */
export const VoicePrivacySection = ({ renderField }: VoicePrivacySectionProps) => {
  const categories = useWatch({ name: VOICE_FIELDS.redactionCategories });
  const callRecording = useWatch({ name: VOICE_FIELDS.callRecording }) === true;
  const hasCategories = redactionCategoryCount(categories) > 0;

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
      {renderField(VOICE_FIELDS.callRecording)}
      {callRecording && renderField(VOICE_FIELDS.callRecordingConsentRequired)}

      {renderField(VOICE_FIELDS.redactionTranscriptEnabled)}
      {renderField(VOICE_FIELDS.redactionRecordingEnabled)}
      {!hasCategories && (
        <p className="rounded-md border border-warn/40 bg-warn/5 px-3 py-2 text-hint text-warn-foreground">
          No categories configured. Nothing will be redacted until you add one.
        </p>
      )}
      {renderField(VOICE_FIELDS.redactionCategories)}
    </VoiceBuilderSection>
  );
};
