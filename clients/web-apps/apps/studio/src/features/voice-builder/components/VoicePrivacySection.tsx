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
          <VoiceTabHeading label="Privacy" title="What the agent removes from a transcript" />
          <p className="text-hint text-muted-foreground">
            Matching values are replaced with [REDACTED:category] before the transcript is saved or
            sent to its webhook.
          </p>
        </div>
      }
    >
      {renderField(VOICE_FIELDS.redactionEnabled)}
      {renderField(VOICE_FIELDS.redactionCategories, !redactionEnabled)}
    </VoiceBuilderSection>
  );
};
