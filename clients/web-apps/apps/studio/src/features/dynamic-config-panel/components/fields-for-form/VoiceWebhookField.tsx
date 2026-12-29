import { Input } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import {
  BaseFieldProps,
  FormField,
  FormItem,
  FormLabelExt,
  FormMessage,
} from "@avplatform/ui/form";
import { FormFieldSizeType } from "@avplatform/ui/types";
import { EyeIcon, EyeSlashIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { useFormContext } from "react-hook-form";

import {
  VOICE_WEBHOOK_SECRET_DESCRIPTION,
  VOICE_WEBHOOK_SECRET_LABEL,
  VOICE_WEBHOOK_SECRET_PLACEHOLDER,
  VOICE_WEBHOOK_SECRET_REFERENCE_MESSAGE,
  isVoiceWebhookSecretReference,
} from "@/utils/voice-webhook/voice-webhook.util";

const VOICE_WEBHOOK_URL_NAME = "__TranscriptWebhookUrl__Voice";
const VOICE_WEBHOOK_SECRET_NAME = "__TranscriptWebhookSecret__Voice";
const DEFAULT_URL_PLACEHOLDER = "https://example.com/voice-transcript";

type VoiceWebhookSecretFieldProps = {
  name?: string;
  label?: string;
  description?: string;
  placeholder?: string;
  disabled?: boolean;
  size?: FormFieldSizeType;
};

/** Edits the Voice Agent Transcript Webhook optional signing secret. */
export const VoiceWebhookSecretField = ({
  name = VOICE_WEBHOOK_SECRET_NAME,
  label = VOICE_WEBHOOK_SECRET_LABEL,
  description = VOICE_WEBHOOK_SECRET_DESCRIPTION,
  placeholder = VOICE_WEBHOOK_SECRET_PLACEHOLDER,
  disabled,
  size = "sm",
}: VoiceWebhookSecretFieldProps) => {
  const [showSecret, setShowSecret] = useState(false);
  const { control, formState } = useFormContext();
  const isDisabled = Boolean(disabled) || formState.disabled;

  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => {
        const fieldDisabled = isDisabled || field.disabled;
        return (
          <FormItem className="space-y-0">
            {label && (
              <FormLabelExt size={size} {...{ label, disabled: fieldDisabled, description }} />
            )}
            <div className="flex items-center gap-2">
              <Input
                {...field}
                value={typeof field.value === "string" ? field.value : ""}
                type={showSecret ? "text" : "password"}
                placeholder={placeholder}
                disabled={fieldDisabled}
                fieldSize={size}
              />
              <Button
                type="button"
                variant="ghost"
                size="icon7"
                onClick={() => {
                  if (fieldDisabled) return;
                  setShowSecret((current) => !current);
                }}
                disabled={fieldDisabled}
                aria-label={showSecret ? "Hide signing secret" : "Show signing secret"}
                aria-pressed={showSecret}
              >
                {showSecret ? (
                  <EyeSlashIcon className="size-3.5" />
                ) : (
                  <EyeIcon className="size-3.5" />
                )}
              </Button>
            </div>
            {isVoiceWebhookSecretReference(field.value) && (
              <p className="text-hint text-warn-foreground">
                {VOICE_WEBHOOK_SECRET_REFERENCE_MESSAGE}
              </p>
            )}
            <FormMessage size={size} />
          </FormItem>
        );
      }}
    />
  );
};

type VoiceWebhookFieldProps = BaseFieldProps & {
  urlName?: string;
  secretName?: string;
  urlLabel?: string;
  urlDescription?: string;
  secretLabel?: string;
  secretDescription?: string;
  disabled?: boolean;
  size?: FormFieldSizeType;
  urlPlaceholder?: string;
  secretPlaceholder?: string;
};

/** Edits the Voice Agent Transcript Webhook endpoint URL and optional signing secret. */
export const VoiceWebhookField = ({
  urlName = VOICE_WEBHOOK_URL_NAME,
  secretName = VOICE_WEBHOOK_SECRET_NAME,
  urlLabel,
  urlDescription,
  secretLabel,
  secretDescription,
  disabled,
  size = "sm",
  urlPlaceholder,
  secretPlaceholder,
}: VoiceWebhookFieldProps) => {
  const { control, formState } = useFormContext();
  const isDisabled = Boolean(disabled) || formState.disabled;

  return (
    <>
      <FormField
        control={control}
        name={urlName}
        render={({ field }) => {
          const fieldDisabled = isDisabled || field.disabled;
          return (
            <FormItem className="mb-3 space-y-0">
              {urlLabel && (
                <FormLabelExt
                  size={size}
                  {...{
                    label: urlLabel,
                    disabled: fieldDisabled,
                    isRequired: true,
                    description: urlDescription,
                  }}
                />
              )}
              <Input
                {...field}
                type="text"
                inputMode="url"
                placeholder={urlPlaceholder ?? DEFAULT_URL_PLACEHOLDER}
                disabled={fieldDisabled}
                fieldSize={size}
              />
              <FormMessage size={size} />
            </FormItem>
          );
        }}
      />
      <VoiceWebhookSecretField
        name={secretName}
        label={secretLabel}
        description={secretDescription}
        placeholder={secretPlaceholder}
        disabled={isDisabled}
        size={size}
      />
    </>
  );
};
