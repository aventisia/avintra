import { Button } from "@avplatform/ui/buttons";
import { Form, InputField, SelectField } from "@avplatform/ui/form";
import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";

import { useFetchPublishedVoiceAgents } from "@/features/03-orchestrator/api-keys";

import {
  MAX_MENU_OPTIONS,
  MIN_MENU_OPTIONS,
  type PhoneNumberFormValues,
  phoneNumberZodSchema,
} from "../constants/voice-telephony-zod-schema.constant";
import type { TelephonyPhoneNumberDto } from "../dtos/telephony-phone-number.dto";
import { useFetchTelephonyPhoneNumbers } from "../hooks/useFetchTelephonyPhoneNumbers.hook";
import { useVoiceTelephonyMutations } from "../hooks/useVoiceTelephonyMutations.hook";

const EMPTY_PHONE_NUMBER: PhoneNumberFormValues = {
  phoneNumber: "",
  routingMode: "agent",
  flowId: "",
  welcomeMessage: "",
  menuOptions: [],
};

/**
 * Maps tenant Twilio numbers to one published VoiceAgent or a DTMF menu and applies their webhook.
 */
export const PhoneNumbersSection = () => {
  const { phoneNumbers, isLoading, isError, refetch } = useFetchTelephonyPhoneNumbers();
  const {
    agents,
    isError: isAgentsError,
    isLoading: isLoadingAgents,
  } = useFetchPublishedVoiceAgents();
  const { showCustomAlertDialog } = useShowAlertHandler();
  const {
    createNumber,
    isCreatingNumber,
    updateNumber,
    isUpdatingNumber,
    deleteNumber,
    isDeletingNumber,
    connectNumber,
    isConnectingNumber,
  } = useVoiceTelephonyMutations();

  const [editingId, setEditingId] = useState<string | null>(null);

  const agentPlaceholder = isLoadingAgents
    ? "Loading agents…"
    : isAgentsError
      ? "Could not load voice agents"
      : "Select a published voice agent";

  const form = useForm<PhoneNumberFormValues>({
    resolver: zodResolver(phoneNumberZodSchema),
    defaultValues: EMPTY_PHONE_NUMBER,
  });
  const { fields, append, remove } = useFieldArray({
    control: form.control,
    name: "menuOptions",
  });

  const routingMode = form.watch("routingMode");
  const isSaving = isCreatingNumber || isUpdatingNumber;

  useEffect(() => {
    if (routingMode !== "menu") return;

    const currentOptions = form.getValues("menuOptions");
    if (currentOptions.length >= MIN_MENU_OPTIONS) return;

    form.setValue("menuOptions", [
      ...currentOptions,
      ...Array.from({ length: MIN_MENU_OPTIONS - currentOptions.length }, () => ({ flowId: "" })),
    ]);
  }, [routingMode, form]);

  const agentOptions = agents.map((agent) => ({
    value: agent.refId,
    label: `${agent.name ?? "Untitled agent"} (v${agent.versionNumber})`,
  }));
  const agentNames = new Map(agents.map((agent) => [agent.refId, agent.name ?? "Untitled agent"]));

  const resetForm = () => {
    setEditingId(null);
    form.reset(EMPTY_PHONE_NUMBER);
  };

  const startEdit = (number: TelephonyPhoneNumberDto) => {
    setEditingId(number.id);
    form.reset({
      phoneNumber: number.phoneNumber,
      routingMode: number.flowId ? "agent" : "menu",
      flowId: number.flowId ?? "",
      welcomeMessage: number.welcomeMessage ?? "",
      menuOptions: number.menuOptions.map((option) => ({ flowId: option.flowId })),
    });
  };

  const submit = form.handleSubmit(async (values) => {
    const payload = {
      phoneNumber: values.phoneNumber.trim(),
      flowId: values.routingMode === "agent" ? values.flowId : null,
      welcomeMessage: values.routingMode === "menu" ? values.welcomeMessage.trim() : "",
      menuOptions:
        values.routingMode === "menu"
          ? values.menuOptions.map((option, index) => ({
              digits: String(index + 1),
              flowId: option.flowId,
            }))
          : [],
    };

    if (editingId) {
      try {
        await updateNumber({ id: editingId, ...payload });
      } catch {
        return;
      }
      resetForm();
      return;
    }

    try {
      await createNumber(payload);
    } catch {
      return;
    }
    form.reset(EMPTY_PHONE_NUMBER);
  });

  const describeRouting = (number: TelephonyPhoneNumberDto) => {
    if (number.flowId) return agentNames.get(number.flowId) ?? "Unavailable agent";
    if (number.menuOptions.length === 0) return "Menu";
    return `Menu: ${number.menuOptions
      .map((option) => `${option.digits} ${agentNames.get(option.flowId) ?? "Unavailable agent"}`)
      .join(" · ")}`;
  };

  const confirmDelete = (id: string, phoneNumber: string) => {
    showCustomAlertDialog({
      title: "Delete phone number?",
      description: `Delete the mapping for ${phoneNumber}? Twilio keeps its current voice webhook untouched.`,
      isDestructive: true,
      confirmBtnText: "Yes, delete",
      confirmActionFn: () => {
        if (editingId === id) resetForm();
        return deleteNumber(id);
      },
    });
  };

  return (
    <section className="rounded-lg border border-line bg-surface p-4">
      <div className="mb-4">
        <h2 className="text-heading text-ink">Phone numbers</h2>
        <p className="text-body-sm text-muted-foreground">
          Each number answers for one published agent or a menu of published agents. Add the number,
          then connect its inbound webhook.
        </p>
      </div>

      <Form
        methods={form}
        onSubmit={submit}
        disabled={isSaving}
        checkDirtyForm={false}
        formClassName="mb-4"
      >
        <div className="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
          <InputField
            name="phoneNumber"
            label="Twilio number"
            placeholder="+14155550123"
            description="The E.164 number owned by the tenant's Twilio account."
          />
          <SelectField
            name="routingMode"
            label="Routing"
            selectOptions={[
              { value: "agent", label: "One agent" },
              { value: "menu", label: "Menu" },
            ]}
          />
          <Button type="submit" disabled={isSaving}>
            {editingId
              ? isUpdatingNumber
                ? "Saving…"
                : "Save changes"
              : isCreatingNumber
                ? "Adding…"
                : "Add number"}
          </Button>
        </div>

        {routingMode === "agent" ? (
          <SelectField
            name="flowId"
            label="Voice agent"
            selectOptions={agentOptions}
            placeholder={agentPlaceholder}
          />
        ) : (
          <div className="grid gap-2">
            <InputField
              name="welcomeMessage"
              label="Welcome message"
              placeholder="Welcome. How can we help you today?"
              description='Optional. Spoken before the menu options when a caller dials this number. Defaults to "Welcome." when blank.'
              maxLength={500}
            />
            {fields.map((field, index) => (
              <div
                key={field.id}
                className="grid items-end gap-2 md:grid-cols-[minmax(0,1fr)_auto]"
              >
                <SelectField
                  name={`menuOptions.${index}.flowId`}
                  label={`Press ${index + 1}`}
                  selectOptions={agentOptions}
                  placeholder={agentPlaceholder}
                />
                <Button
                  type="button"
                  size="xs"
                  variant="caution"
                  disabled={fields.length <= MIN_MENU_OPTIONS}
                  onClick={() => remove(index)}
                >
                  Remove
                </Button>
              </div>
            ))}
            <div>
              <Button
                type="button"
                size="xs"
                variant="outline"
                disabled={fields.length >= MAX_MENU_OPTIONS}
                onClick={() => append({ flowId: "" })}
              >
                Add option
              </Button>
            </div>
          </div>
        )}

        {editingId && (
          <div className="flex justify-end">
            <Button type="button" size="sm" variant="outline" onClick={resetForm}>
              Cancel
            </Button>
          </div>
        )}
      </Form>

      {isLoading ? (
        <div className="h-28 animate-pulse rounded-md bg-sunken" aria-hidden="true" />
      ) : isError ? (
        <div>
          <p role="alert" className="text-body-sm text-destructive">
            Phone numbers could not be loaded.
          </p>
          <Button variant="outline" className="mt-2" onClick={() => void refetch()}>
            Try again
          </Button>
        </div>
      ) : phoneNumbers.length === 0 ? (
        <p className="rounded-md bg-sunken/80 px-3 py-4 text-body-sm text-muted-foreground">
          No phone numbers yet. Add one above to give an agent a phone channel.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[36rem] text-left text-body-sm">
            <thead className="text-hint uppercase tracking-wide text-muted-foreground">
              <tr className="border-b border-line">
                <th scope="col" className="px-2 py-2 font-medium">
                  Number
                </th>
                <th scope="col" className="px-2 py-2 font-medium">
                  Agent
                </th>
                <th scope="col" className="px-2 py-2 font-medium">
                  Webhook
                </th>
                <th scope="col" className="px-2 py-2 text-right font-medium">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {phoneNumbers.map((number) => (
                <tr key={number.id}>
                  <td className="px-2 py-3 font-medium tabular-nums text-ink">
                    {number.phoneNumber}
                  </td>
                  <td className="px-2 py-3 text-ink-2">{describeRouting(number)}</td>
                  <td className="px-2 py-3">
                    <span
                      className={
                        number.voiceUrlApplied
                          ? "rounded-full bg-ok/10 px-2 py-0.5 text-hint font-medium text-ok"
                          : "rounded-full bg-warn/10 px-2 py-0.5 text-hint font-medium text-warn"
                      }
                    >
                      {number.voiceUrlApplied ? "Connected" : "Not connected"}
                    </span>
                  </td>
                  <td className="px-2 py-3">
                    <div className="flex justify-end gap-2">
                      <Button size="xs" variant="outline" onClick={() => startEdit(number)}>
                        Edit
                      </Button>
                      {!number.voiceUrlApplied && (
                        <Button
                          size="xs"
                          variant="outline"
                          disabled={isConnectingNumber}
                          onClick={() => connectNumber(number.id)}
                        >
                          Connect
                        </Button>
                      )}
                      <Button
                        size="xs"
                        variant="caution"
                        disabled={isDeletingNumber}
                        onClick={() => confirmDelete(number.id, number.phoneNumber)}
                      >
                        Delete
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
};
