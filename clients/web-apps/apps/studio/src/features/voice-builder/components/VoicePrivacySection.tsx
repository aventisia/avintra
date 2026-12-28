import { Input, Switch } from "@avplatform/ui";
import { FieldHelpPopover } from "@avplatform/ui/form";
import { cn } from "@avplatform/ui/lib";
import { RecordIcon, ShieldCheckIcon, WebhooksLogoIcon } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { useController, useFormContext, useWatch } from "react-hook-form";

import { VoiceWebhookSecretField } from "@/features/dynamic-config-panel";
import {
  hasRedactionModel,
  redactionCategoryCount,
} from "@/utils/voice-redaction/voice-redaction.util";
import {
  VOICE_WEBHOOK_SECRET_DESCRIPTION,
  VOICE_WEBHOOK_SECRET_LABEL,
} from "@/utils/voice-webhook/voice-webhook.util";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import { isVoiceWebhookConfigured } from "../utils/voice-builder.util";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceStage } from "./VoiceStage";
import { VoiceTabHeading } from "./VoiceTabHeading";

type VoicePrivacySectionProps = {
  /** Renders a node config field. */
  renderField: (name: string, disabled?: boolean) => ReactNode;
  /** Renders the redaction model picker with its pickers side by side. */
  renderModelField: (name: string) => ReactNode;
};

/** Privacy tab: call recording consent and personal-data redaction, on one rail. */
export const VoicePrivacySection = ({
  renderField,
  renderModelField,
}: VoicePrivacySectionProps) => {
  const { setValue, formState } = useFormContext();
  const readOnly = formState.disabled;
  const [
    callRecording,
    categories,
    transcriptRedaction,
    recordingRedaction,
    redactionModel,
    webhookEnabled,
    webhookUrl,
    webhookSecret,
  ] = useWatch({
    name: [
      VOICE_FIELDS.callRecording,
      VOICE_FIELDS.redactionCategories,
      VOICE_FIELDS.redactionTranscriptEnabled,
      VOICE_FIELDS.redactionRecordingEnabled,
      VOICE_FIELDS.redactionModel,
      VOICE_FIELDS.transcriptWebhookEnabled,
      VOICE_FIELDS.transcriptWebhookUrl,
      VOICE_FIELDS.transcriptWebhookSecret,
    ],
  });

  const categoryCount = redactionCategoryCount(categories);
  const redactionEnabled = transcriptRedaction === true || recordingRedaction === true;
  const modelReady = hasRedactionModel(redactionModel);
  const isRedactionReady = categoryCount > 0 && modelReady;
  const webhookConfigured = isVoiceWebhookConfigured({
    [VOICE_FIELDS.transcriptWebhookEnabled]: webhookEnabled,
    [VOICE_FIELDS.transcriptWebhookUrl]: webhookUrl,
    [VOICE_FIELDS.transcriptWebhookSecret]: webhookSecret,
  });

  const setOptions = { shouldDirty: true, shouldValidate: true };

  const setRedactionEnabled = (enabled: boolean) => {
    if (readOnly) return;
    setValue(VOICE_FIELDS.redactionTranscriptEnabled, enabled, setOptions);
    setValue(VOICE_FIELDS.redactionRecordingEnabled, enabled, setOptions);
  };

  const setCallRecording = (enabled: boolean) => {
    if (readOnly) return;
    setValue(VOICE_FIELDS.callRecording, enabled, setOptions);
    if (enabled && redactionEnabled)
      setValue(VOICE_FIELDS.redactionRecordingEnabled, true, setOptions);
  };

  const setWebhookEnabled = (enabled: boolean) => {
    if (readOnly) return;
    setValue(VOICE_FIELDS.transcriptWebhookEnabled, enabled, setOptions);
  };

  return (
    <VoiceBuilderSection
      id="privacy"
      intro={
        <div className="space-y-1">
          <VoiceTabHeading label="Privacy" title="What the agent records and removes" />
          <p className="text-hint text-muted-foreground">
            Applies to saved data only; live calls keep the real values.
          </p>
        </div>
      }
    >
      <ol aria-label="Privacy settings" className="pt-1">
        <VoiceStage
          Icon={RecordIcon}
          tone="magenta"
          role="Records"
          title="Call recording"
          description="Store call audio with the conversation."
          hasNext
          mark={callRecording ? "ready" : "idle"}
          aside={
            <Switch
              size="sm"
              checked={callRecording === true}
              onCheckedChange={setCallRecording}
              disabled={readOnly}
              aria-label="Enable call recording"
            />
          }
        >
          <div className={cn(!callRecording && "hidden")}>
            <PrivacySwitchRow
              name={VOICE_FIELDS.callRecordingConsentRequired}
              label="Require caller consent"
              help="Ask before recording. Off: the agent announces recording and starts."
              disabled={readOnly}
            />
          </div>
        </VoiceStage>

        <VoiceStage
          Icon={ShieldCheckIcon}
          tone="teal"
          role="Removes"
          title="Personal data redaction"
          description="Hide personal data in saved transcripts and recordings."
          hasNext
          mark={!redactionEnabled ? "idle" : isRedactionReady ? "ready" : "todo"}
          aside={
            <Switch
              size="sm"
              checked={redactionEnabled}
              onCheckedChange={setRedactionEnabled}
              disabled={readOnly}
              aria-label="Enable personal data redaction"
            />
          }
        >
          <div className={cn("space-y-3", !redactionEnabled && "hidden")}>
            <div className="space-y-2">
              <PrivacySwitchRow
                name={VOICE_FIELDS.redactionTranscriptEnabled}
                label="Redact saved transcripts"
                help="Redacts AI-detected personal data in saved transcripts, chat history, and tool calls. Live captions are unchanged."
                disabled={readOnly}
              />
              <PrivacySwitchRow
                name={VOICE_FIELDS.redactionRecordingEnabled}
                label="Mute saved recordings"
                help="Mutes AI-detected personal data in saved recordings. Needs call recording on. Live audio is unchanged."
                hint={callRecording ? undefined : "Needs call recording"}
                disabled={!callRecording || readOnly}
              />
            </div>

            <div className="space-y-2">
              <span className="flex items-center gap-0.5 text-[13px]/[18px] font-medium text-ink">
                AI redaction model
                <FieldHelpPopover content="Detects every category below in saved transcripts and recorded speech. Required when redaction is on. Leave the credential empty to use platform credentials." />
              </span>
              {renderModelField(VOICE_FIELDS.redactionModel)}
              {categoryCount > 0 && !modelReady && (
                <p className="text-hint text-warn-foreground">
                  Pick a model; redaction cannot be published without one.
                </p>
              )}
            </div>

            {renderField(VOICE_FIELDS.redactionCategories)}
            {categoryCount === 0 && (
              <p className="text-hint text-warn-foreground">
                Add a category; nothing is redacted without one.
              </p>
            )}
          </div>
        </VoiceStage>

        <VoiceStage
          Icon={WebhooksLogoIcon}
          tone="sky"
          role="Sends"
          title="Transcript webhook"
          description="Send a transcript-ready notification to your endpoint after each call ends, including test calls."
          mark={!webhookEnabled ? "idle" : webhookConfigured ? "ready" : "todo"}
          aside={
            <Switch
              size="sm"
              checked={webhookEnabled === true}
              onCheckedChange={setWebhookEnabled}
              disabled={readOnly}
              aria-label="Enable transcript webhook"
            />
          }
        >
          <div className={cn("space-y-3", !webhookEnabled && !webhookSecret && "hidden")}>
            <div className={cn(!webhookEnabled && "hidden")}>
              <WebhookUrlInput disabled={!webhookEnabled || readOnly} />
            </div>
            <div className="space-y-1.5">
              <VoiceWebhookSecretField
                name={VOICE_FIELDS.transcriptWebhookSecret}
                label={VOICE_WEBHOOK_SECRET_LABEL}
                description={VOICE_WEBHOOK_SECRET_DESCRIPTION}
                disabled={readOnly}
              />
            </div>
            <p className={cn("text-hint text-muted-foreground", !webhookEnabled && "hidden")}>
              Sent after each call ends, including test calls; carries call metadata only, never
              transcript content. Temporary failures are retried. Redirects and private targets are
              blocked. Failures are logged and never interrupt the call.
            </p>
          </div>
        </VoiceStage>
      </ol>
    </VoiceBuilderSection>
  );
};

const WebhookUrlInput = ({ disabled }: { disabled: boolean }) => {
  const { field } = useController({ name: VOICE_FIELDS.transcriptWebhookUrl });

  return (
    <div className="space-y-1">
      <span className="flex items-center gap-0.5 text-[13px]/[18px] font-medium text-ink">
        Endpoint URL
        <FieldHelpPopover content="HTTPS endpoint that receives a transcript-ready notification after each call ends." />
      </span>
      <Input
        {...field}
        type="text"
        inputMode="url"
        placeholder="https://example.com/voice-transcript"
        disabled={disabled}
        fieldSize="sm"
      />
    </div>
  );
};

type PrivacySwitchRowProps = {
  name: string;
  label: string;
  /** Explanation shown in the info popover instead of under the label. */
  help: string;
  /** Short inline note, shown only when it explains why the row is off. */
  hint?: string;
  disabled?: boolean;
};

const PrivacySwitchRow = ({ name, label, help, hint, disabled }: PrivacySwitchRowProps) => {
  const { field } = useController({ name });
  const isDisabled = Boolean(disabled) || field.disabled;

  return (
    <div className="flex items-center justify-between gap-4 rounded-md border border-line px-3 py-2">
      <span className="flex min-w-0 items-center gap-0.5 text-[13px]/[18px] font-medium text-ink">
        <span className="truncate">{label}</span>
        <FieldHelpPopover content={help} />
        {hint && <span className="ml-2 text-hint font-normal text-muted-foreground">{hint}</span>}
      </span>
      <Switch
        size="sm"
        checked={field.value === true}
        onCheckedChange={(checked) => {
          if (isDisabled) return;
          field.onChange(checked);
        }}
        disabled={isDisabled}
        aria-label={label}
      />
    </div>
  );
};
