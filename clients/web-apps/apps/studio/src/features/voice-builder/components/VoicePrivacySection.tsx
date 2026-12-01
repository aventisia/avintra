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
            Recordings start only when call recording is on. When caller consent is required, the
            caller must agree first; otherwise the agent only announces the recording. Personal data
            can be removed from saved transcripts and stored recordings based on the categories you
            define.
          </p>
        </div>
      }
    >
      {renderField(VOICE_FIELDS.callRecording)}
      <p className="text-hint text-muted-foreground">
        Off by default. Audio is stored with the conversation until the tenant&apos;s history
        retention removes it, and only the conversation owner can request a short-lived download
        link.
      </p>
      {callRecording && (
        <>
          {renderField(VOICE_FIELDS.callRecordingConsentRequired)}
          <p className="text-hint text-muted-foreground">
            When on, the caller can decline recording and keep talking. When off, the agent
            announces that the call is recorded for quality purposes and starts recording without
            asking.
          </p>
        </>
      )}

      {renderField(VOICE_FIELDS.redactionTranscriptEnabled)}
      {renderField(VOICE_FIELDS.redactionRecordingEnabled)}
      {!hasCategories && (
        <p className="rounded-md border border-warn/40 bg-warn/5 px-3 py-2 text-hint text-warn-foreground">
          No categories configured. Nothing will be redacted until you add one.
        </p>
      )}
      {renderField(VOICE_FIELDS.redactionCategories)}
      <p className="text-hint text-muted-foreground">
        Transcript redaction removes matching data from saved transcripts, chat history, and
        webhooks. Live captions and speech keep the actual values. Voice redaction mutes matching
        speech in the stored recording after the call ends.
      </p>
    </VoiceBuilderSection>
  );
};
