import type { ReactNode } from "react";
import { useWatch } from "react-hook-form";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceTabHeading } from "./VoiceTabHeading";

type VoicePrivacySectionProps = {
  /** Renders a node config field, optionally disabled by a controlling switch. */
  renderField: (name: string, disabled?: boolean) => ReactNode;
};

/** Privacy tab: which personal data is replaced before a transcript is stored or delivered. */
export const VoicePrivacySection = ({ renderField }: VoicePrivacySectionProps) => {
  const redactionEnabled = useWatch({ name: VOICE_FIELDS.redactionEnabled }) === true;

  return (
    <VoiceBuilderSection
      id="privacy"
      intro={
        <div className="space-y-1">
          <VoiceTabHeading label="Privacy" title="What the agent records and removes" />
          <p className="text-hint text-muted-foreground">
            Recordings start only when the caller consents, and the agent announces them at the
            start of the call. Matching personal data is replaced with [REDACTED:category] before
            the transcript is saved or sent to its webhook.
          </p>
        </div>
      }
    >
      {renderField(VOICE_FIELDS.callRecording)}
      <p className="text-hint text-muted-foreground">
        Off by default. When on, the caller can decline recording and keep talking. Audio is stored
        with the conversation until the tenant's history retention removes it, and only the
        conversation owner can request a short-lived download link. Audio is not redacted; keep
        transcript redaction on for written data.
      </p>
      {renderField(VOICE_FIELDS.redactionEnabled)}
      {renderField(VOICE_FIELDS.redactionCategories, !redactionEnabled)}
    </VoiceBuilderSection>
  );
};
