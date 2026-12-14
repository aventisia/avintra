import { Button } from "@avplatform/ui/buttons";
import { Form, InputField, SelectField } from "@avplatform/ui/form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";

import {
  type TelephonySettingFormValues,
  telephonySettingZodSchema,
} from "../constants/voice-telephony-zod-schema.constant";
import { useFetchTenantTelephonySetting } from "../hooks/useFetchTenantTelephonySetting.hook";
import { useFetchTwilioCredentials } from "../hooks/useFetchTwilioCredentials.hook";
import { useVoiceTelephonyMutations } from "../hooks/useVoiceTelephonyMutations.hook";

const EMPTY_SETTING: TelephonySettingFormValues = {
  twilioCredentialId: "",
  callerIdNumber: "",
  sipDomain: "",
  sipFromNumber: "",
};

/**
 * Tenant-wide Twilio identity and SIP defaults used by every VoiceAgent channel.
 */
export const TelephonySettingsSection = () => {
  const { setting, isLoading, isError, refetch } = useFetchTenantTelephonySetting();
  const { credentials, isLoading: isLoadingCredentials } = useFetchTwilioCredentials();
  const { updateSettings, isUpdatingSettings } = useVoiceTelephonyMutations();

  const form = useForm<TelephonySettingFormValues>({
    resolver: zodResolver(telephonySettingZodSchema),
    defaultValues: EMPTY_SETTING,
  });

  useEffect(() => {
    if (!setting) return;
    form.reset({
      twilioCredentialId: setting.twilioCredentialId,
      callerIdNumber: setting.callerIdNumber,
      sipDomain: setting.sipDomain,
      sipFromNumber: setting.sipFromNumber,
    });
  }, [setting, form]);

  const selectedCredentialId = form.watch("twilioCredentialId");
  const credentialOptions = credentials.some((option) => option.value === selectedCredentialId)
    ? credentials
    : [
        ...(setting?.twilioCredentialId
          ? [
              {
                value: setting.twilioCredentialId,
                label: setting.twilioCredentialName || "Unresolved credential",
              },
            ]
          : []),
        ...credentials,
      ];

  const submit = form.handleSubmit(async (values) => {
    try {
      await updateSettings({
        twilioCredentialId: values.twilioCredentialId,
        twilioCredentialName:
          credentialOptions.find((option) => option.value === values.twilioCredentialId)?.label ??
          "",
        callerIdNumber: values.callerIdNumber.trim(),
        sipDomain: values.sipDomain.trim(),
        sipFromNumber: values.sipFromNumber.trim(),
      });
    } catch {
      return;
    }
    form.reset(values);
  });

  if (isLoading) return <SectionSkeleton />;
  if (isError)
    return (
      <SectionError
        message="Telephony settings could not be loaded."
        onRetry={() => void refetch()}
      />
    );

  return (
    <section className="rounded-lg border border-line bg-surface p-4">
      <div className="mb-4">
        <h2 className="text-heading text-ink">Telephony settings</h2>
        <p className="text-body-sm text-muted-foreground">
          One Twilio account per tenant powers phone calls and SIP escalation for every agent.
        </p>
      </div>

      <Form methods={form} onSubmit={submit} disabled={isUpdatingSettings} checkDirtyForm={false}>
        <div className="grid gap-3 md:grid-cols-2">
          <SelectField
            name="twilioCredentialId"
            label="Twilio credential"
            isRequired
            selectOptions={credentialOptions}
            placeholder={
              isLoadingCredentials ? "Loading credentials…" : "Select a Twilio credential"
            }
            description="A Twilio vault credential from the current space or tenant that holds the Account SID and Auth Token."
          />
          <InputField
            name="callerIdNumber"
            label="Caller ID"
            placeholder="+14155550123"
            description="Optional. The shared E.164 number callers see on outbound calls when an agent has no mapped number."
          />
          <InputField
            name="sipDomain"
            label="SIP domain"
            placeholder="example.pstn.twilio.com"
            description="Optional. Default Twilio SIP domain for SIP escalation rules."
          />
          <InputField
            name="sipFromNumber"
            label="SIP from number"
            placeholder="+14155550123"
            description="Optional. The E.164 number presented as From on SIP calls."
          />
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <p className="text-hint text-muted-foreground">
            Need a credential?{" "}
            <Link to="/tenant/credentials" className="text-primary-text hover:underline">
              Add a Twilio credential
            </Link>
            .
          </p>
          <Button type="submit" disabled={isUpdatingSettings}>
            {isUpdatingSettings ? "Saving…" : "Save settings"}
          </Button>
        </div>
      </Form>
    </section>
  );
};

const SectionSkeleton = () => (
  <div className="h-56 animate-pulse rounded-lg bg-sunken" aria-hidden="true" />
);

const SectionError = ({ message, onRetry }: { message: string; onRetry: () => void }) => (
  <div className="rounded-lg border border-line bg-surface p-4">
    <p role="alert" className="text-body font-semibold text-ink">
      {message}
    </p>
    <Button variant="outline" className="mt-2" onClick={onRetry}>
      Try again
    </Button>
  </div>
);
