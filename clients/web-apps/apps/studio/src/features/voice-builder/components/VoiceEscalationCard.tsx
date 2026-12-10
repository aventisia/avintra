import { Input, Switch, Textarea } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import {
  ArrowDownIcon,
  ArrowUpIcon,
  PhoneCallIcon,
  PlusIcon,
  TrashIcon,
} from "@phosphor-icons/react";
import { type ReactNode, useId, useMemo } from "react";
import { useController, useFormContext, useWatch } from "react-hook-form";

import {
  ConfigFieldCard,
  ConfigFieldCount,
  VaultCredentialSelectField,
} from "@/features/dynamic-config-panel";

import {
  VOICE_ESCALATION_LIMITS,
  VOICE_FIELDS,
  VOICE_SIP_TARGET_LABELS,
} from "../constants/voice-builder.constant";
import type {
  VoiceEscalationDestination,
  VoiceEscalationDestinationType,
  VoiceEscalationRule,
  VoiceEscalationRuleErrors,
  VoiceSipDestination,
  VoiceSipTargetType,
} from "../types/voice-builder.type";
import {
  createEscalationRule,
  getDestinationErrors,
  getEscalationRuleErrors,
  getTelephonyErrors,
  hasUnreadableEscalationRules,
  readEscalationRules,
  resolveSipCallTo,
} from "../utils/voice-builder.util";

const EMPTY_SIP: VoiceSipDestination = {
  targetType: "queue",
  targetValue: "",
  sipDomain: "",
  dtmf: "",
};

const emptyDestination = (type: VoiceEscalationDestinationType): VoiceEscalationDestination =>
  type === "sip" ? { type, sip: { ...EMPTY_SIP } } : { type, phone: { number: "" } };

// IMPORTANT NOTE: both branches stay on the rule while editing so toggling the
// destination type back does not lose what was typed; the save path stores only
// the selected branch.
const withDestinationType = (
  rule: VoiceEscalationRule,
  type: VoiceEscalationDestinationType,
): VoiceEscalationRule => ({
  ...rule,
  type,
  phone: rule.phone ?? { number: "" },
  sip: rule.sip ?? { ...EMPTY_SIP },
});

const withFallbackType = (
  fallback: VoiceEscalationDestination,
  type: VoiceEscalationDestinationType,
): VoiceEscalationDestination => ({
  ...fallback,
  type,
  phone: fallback.phone ?? { number: "" },
  sip: fallback.sip ?? { ...EMPTY_SIP },
});

/** Handover tab card: the ordered escalation destinations a caller can be transferred to. */
export const VoiceEscalationCard = () => {
  const { setValue } = useFormContext();
  const { field: enabledField } = useController({ name: VOICE_FIELDS.escalationEnabled });
  const { field: rulesField } = useController({ name: VOICE_FIELDS.escalationRules });
  const enabled = enabledField.value === true;

  const [storedRules, legacyDestination, legacyCondition, storedSipDomain] = useWatch({
    name: [
      VOICE_FIELDS.escalationRules,
      VOICE_FIELDS.escalationDestination,
      VOICE_FIELDS.escalationCondition,
      VOICE_FIELDS.telephonySipDomain,
    ],
  });
  const defaultSipDomain = typeof storedSipDomain === "string" ? storedSipDomain : "";
  const rules = useMemo(
    () =>
      readEscalationRules({
        [VOICE_FIELDS.escalationEnabled]: enabled,
        [VOICE_FIELDS.escalationRules]: storedRules,
        [VOICE_FIELDS.escalationDestination]: legacyDestination,
        [VOICE_FIELDS.escalationCondition]: legacyCondition,
      }),
    [enabled, storedRules, legacyDestination, legacyCondition],
  );

  const writeRules = (next: VoiceEscalationRule[]) => {
    rulesField.onChange(next);
    const first = next[0];
    setValue(
      VOICE_FIELDS.escalationDestination,
      first?.type === "phone" ? (first.phone?.number.trim() ?? "") : "",
      { shouldDirty: true },
    );
    setValue(VOICE_FIELDS.escalationCondition, first?.condition.trim() ?? "", {
      shouldDirty: true,
    });
  };

  const updateRule = (index: number, next: VoiceEscalationRule) =>
    writeRules(rules.map((rule, position) => (position === index ? next : rule)));

  const moveRule = (index: number, offset: number) => {
    const target = index + offset;
    if (target < 0 || target >= rules.length) return;
    const next = [...rules];
    [next[index], next[target]] = [next[target], next[index]];
    writeRules(next);
  };

  const canAddRule = rules.length < VOICE_ESCALATION_LIMITS.maxRules;

  return (
    <ConfigFieldCard
      Icon={PhoneCallIcon}
      tone="magenta"
      label="Escalates"
      title="Escalation to a person"
      description="Rules are tried in order when the caller asks for a person or matches a condition. Each rule can name one fallback destination."
      aside={
        <span className="flex shrink-0 items-center gap-2.5">
          <ConfigFieldCount count={rules.length} noun={rules.length === 1 ? "rule" : "rules"} />
          <Switch
            size="sm"
            checked={enabled}
            onCheckedChange={enabledField.onChange}
            aria-label="Enable escalation"
          />
        </span>
      }
    >
      <div className={cn("space-y-3", !enabled && "hidden")}>
        <TelephonyFields />
        {hasUnreadableEscalationRules(storedRules) && (
          <p role="alert" className="rounded-md border border-bad/40 px-3 py-2 text-hint text-bad">
            Saved escalation rules could not be read. Add a destination to replace them.
          </p>
        )}
        {rules.length === 0 ? (
          <p className="rounded-md border border-dashed border-line px-3 py-4 text-center text-hint text-muted-foreground">
            No destinations yet. Add a phone number or SIP target to hand the call to a person.
          </p>
        ) : (
          <ol aria-label="Escalation rules" className="space-y-3">
            {rules.map((rule, index) => (
              <VoiceEscalationRuleEditor
                key={rule.id}
                rule={rule}
                index={index}
                count={rules.length}
                defaultSipDomain={defaultSipDomain}
                onChange={(next) => updateRule(index, next)}
                onMove={(offset) => moveRule(index, offset)}
                onRemove={() => writeRules(rules.filter((_, position) => position !== index))}
              />
            ))}
          </ol>
        )}

        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!canAddRule}
          onClick={() => writeRules([...rules, createEscalationRule(rules)])}
        >
          <PlusIcon aria-hidden="true" className="size-4" />
          Add destination
        </Button>
        {!canAddRule && (
          <p className="text-hint text-muted-foreground">
            Up to {VOICE_ESCALATION_LIMITS.maxRules} destinations per agent.
          </p>
        )}

        <EscalationFallbackFields />
      </div>

      {!enabled && rules.length > 0 && (
        <p className="text-hint text-muted-foreground">
          {rules.length} destination{rules.length === 1 ? "" : "s"} saved. Turn escalation on to use
          them.
        </p>
      )}
    </ConfigFieldCard>
  );
};

const TelephonyFields = () => {
  const id = useId();
  const callerId = useController({ name: VOICE_FIELDS.telephonyCallerId });
  const sipFromNumber = useController({ name: VOICE_FIELDS.telephonySipFromNumber });
  const sipDomain = useController({ name: VOICE_FIELDS.telephonySipDomain });
  const readValue = (value: unknown) => (typeof value === "string" ? value : "");
  const errors = getTelephonyErrors({
    callerIdNumber: readValue(callerId.field.value),
    sipDomain: readValue(sipDomain.field.value),
    sipFromNumber: readValue(sipFromNumber.field.value),
  });

  return (
    <div className="space-y-2 rounded-md border border-line bg-sunken/40 p-3">
      <p className="text-label font-medium text-ink-2">Twilio account</p>
      <VaultCredentialSelectField
        name={VOICE_FIELDS.telephonyCredentialName}
        label="Twilio credential"
        placeholder="Select a Twilio credential"
      />
      <div className="grid gap-2 sm:grid-cols-2">
        <VoiceField id={`${id}-caller-id`} label="Caller ID" error={errors.callerIdNumber}>
          <Input
            id={`${id}-caller-id`}
            fieldSize="sm"
            value={readValue(callerId.field.value)}
            placeholder="+60123456789"
            inputMode="tel"
            maxLength={VOICE_ESCALATION_LIMITS.maxPhoneLength}
            aria-invalid={Boolean(errors.callerIdNumber)}
            onChange={callerId.field.onChange}
          />
        </VoiceField>
        <VoiceField id={`${id}-sip-from`} label="SIP from number" error={errors.sipFromNumber}>
          <Input
            id={`${id}-sip-from`}
            fieldSize="sm"
            value={readValue(sipFromNumber.field.value)}
            placeholder="+60123456789"
            inputMode="tel"
            maxLength={VOICE_ESCALATION_LIMITS.maxPhoneLength}
            aria-invalid={Boolean(errors.sipFromNumber)}
            onChange={sipFromNumber.field.onChange}
          />
        </VoiceField>
      </div>
      <VoiceField id={`${id}-sip-domain`} label="SIP domain" error={errors.sipDomain}>
        <Input
          id={`${id}-sip-domain`}
          fieldSize="sm"
          value={readValue(sipDomain.field.value)}
          placeholder="acme.sip.twilio.com"
          maxLength={VOICE_ESCALATION_LIMITS.maxSipDomainLength}
          aria-invalid={Boolean(errors.sipDomain)}
          onChange={sipDomain.field.onChange}
        />
      </VoiceField>
      <p className="text-hint text-muted-foreground">
        Phone rules present the caller ID. SIP rules dial through this domain and from number unless
        a rule names its own domain.
      </p>
    </div>
  );
};

type RuleEditorProps = {
  rule: VoiceEscalationRule;
  index: number;
  count: number;
  defaultSipDomain: string;
  onChange: (rule: VoiceEscalationRule) => void;
  onMove: (offset: number) => void;
  onRemove: () => void;
};

const VoiceEscalationRuleEditor = ({
  rule,
  index,
  count,
  defaultSipDomain,
  onChange,
  onMove,
  onRemove,
}: RuleEditorProps) => {
  const id = useId();
  const errors = getEscalationRuleErrors(rule, defaultSipDomain);

  return (
    <li className="space-y-3 rounded-md border border-line bg-sunken/40 p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-label uppercase text-muted-foreground">
          Rule {index + 1}
        </span>
        <span className="flex items-center gap-1">
          <Button
            type="button"
            variant="ghost"
            size="xs"
            aria-label={`Move rule ${index + 1} up`}
            disabled={index === 0}
            onClick={() => onMove(-1)}
          >
            <ArrowUpIcon aria-hidden="true" className="size-3.5" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            aria-label={`Move rule ${index + 1} down`}
            disabled={index === count - 1}
            onClick={() => onMove(1)}
          >
            <ArrowDownIcon aria-hidden="true" className="size-3.5" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            aria-label={`Remove rule ${index + 1}`}
            onClick={onRemove}
          >
            <TrashIcon aria-hidden="true" className="size-3.5" />
          </Button>
        </span>
      </div>

      <div className="grid gap-2 sm:grid-cols-2">
        <VoiceField id={`${id}-label`} label="Label" error={errors.label}>
          <Input
            id={`${id}-label`}
            fieldSize="sm"
            value={rule.label}
            maxLength={VOICE_ESCALATION_LIMITS.maxLabelLength}
            placeholder="Billing"
            aria-invalid={Boolean(errors.label)}
            onChange={(event) => onChange({ ...rule, label: event.target.value })}
          />
        </VoiceField>
        <VoiceField id={`${id}-type`} label="Destination">
          <Select
            value={rule.type}
            onValueChange={(value) =>
              onChange(withDestinationType(rule, value === "sip" ? "sip" : "phone"))
            }
          >
            <SelectTrigger id={`${id}-type`} size="sm" aria-label="Destination type">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="phone">Phone number</SelectItem>
              <SelectItem value="sip">SIP warm transfer</SelectItem>
            </SelectContent>
          </Select>
        </VoiceField>
      </div>

      <VoiceField id={`${id}-condition`} label="When" error={errors.condition}>
        <Textarea
          id={`${id}-condition`}
          size="sm"
          value={rule.condition}
          maxLength={VOICE_ESCALATION_LIMITS.maxConditionLength}
          placeholder="Caller asks about invoices, payments, or refunds"
          aria-invalid={Boolean(errors.condition)}
          onChange={(event) => onChange({ ...rule, condition: event.target.value })}
        />
      </VoiceField>

      <DestinationFields
        idPrefix={id}
        destination={
          rule.type === "sip"
            ? { type: "sip", sip: rule.sip ?? { ...EMPTY_SIP } }
            : { type: "phone", phone: rule.phone ?? { number: "" } }
        }
        errors={errors}
        defaultSipDomain={defaultSipDomain}
        onChange={(destination) =>
          onChange({
            ...rule,
            phone: destination.phone,
            sip: destination.sip,
          })
        }
      />

      <FallbackDestination
        idPrefix={id}
        rule={rule}
        error={errors.fallback}
        defaultSipDomain={defaultSipDomain}
        onChange={(destination) => onChange({ ...rule, fallbackDestination: destination })}
      />
    </li>
  );
};

type DestinationFieldsProps = {
  idPrefix: string;
  destination: VoiceEscalationDestination;
  errors: VoiceEscalationRuleErrors;
  defaultSipDomain: string;
  onChange: (destination: VoiceEscalationDestination) => void;
};

const DestinationFields = ({
  idPrefix,
  destination,
  errors,
  defaultSipDomain,
  onChange,
}: DestinationFieldsProps) => {
  if (destination.type === "sip") {
    const sip = destination.sip ?? { ...EMPTY_SIP };
    const preview = resolveSipCallTo(sip, defaultSipDomain);
    const isUri = sip.targetType === "uri";

    return (
      <div className="space-y-2">
        <div className="grid gap-2 sm:grid-cols-2">
          <VoiceField id={`${idPrefix}-sip-type`} label="Target type">
            <Select
              value={sip.targetType}
              onValueChange={(value) => {
                const targetType = value as VoiceSipTargetType;
                onChange({
                  type: "sip",
                  sip: {
                    ...sip,
                    targetType,
                    dtmf: targetType === "queue" || targetType === "extension" ? sip.dtmf : "",
                  },
                });
              }}
            >
              <SelectTrigger id={`${idPrefix}-sip-type`} size="sm" aria-label="SIP target type">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(VOICE_SIP_TARGET_LABELS) as VoiceSipTargetType[]).map((value) => (
                  <SelectItem key={value} value={value}>
                    {VOICE_SIP_TARGET_LABELS[value]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </VoiceField>
          <VoiceField
            id={`${idPrefix}-sip-value`}
            label={isUri ? "SIP URI" : "Queue, DID, or extension"}
            error={errors.sipTargetValue}
          >
            <Input
              id={`${idPrefix}-sip-value`}
              fieldSize="sm"
              value={sip.targetValue}
              placeholder={isUri ? "sip:7001@acme.sip.twilio.com" : "7001"}
              aria-invalid={Boolean(errors.sipTargetValue)}
              onChange={(event) =>
                onChange({ type: "sip", sip: { ...sip, targetValue: event.target.value } })
              }
            />
          </VoiceField>
        </div>

        <div className="grid gap-2 sm:grid-cols-2">
          <VoiceField
            id={`${idPrefix}-sip-domain`}
            label="SIP domain (optional)"
            error={errors.sipDomain}
          >
            <Input
              id={`${idPrefix}-sip-domain`}
              fieldSize="sm"
              value={sip.sipDomain}
              placeholder="acme.sip.twilio.com"
              disabled={isUri}
              aria-invalid={Boolean(errors.sipDomain)}
              onChange={(event) =>
                onChange({ type: "sip", sip: { ...sip, sipDomain: event.target.value } })
              }
            />
          </VoiceField>
          {(sip.targetType === "queue" || sip.targetType === "extension") && (
            <VoiceField id={`${idPrefix}-dtmf`} label="DTMF (optional)" error={errors.dtmf}>
              <Input
                id={`${idPrefix}-dtmf`}
                fieldSize="sm"
                value={sip.dtmf}
                placeholder="wwww7001#"
                maxLength={VOICE_ESCALATION_LIMITS.maxDtmfLength}
                aria-invalid={Boolean(errors.dtmf)}
                onChange={(event) =>
                  onChange({ type: "sip", sip: { ...sip, dtmf: event.target.value } })
                }
              />
            </VoiceField>
          )}
        </div>

        <p className="text-hint text-muted-foreground">
          Dials{" "}
          <span className="font-mono text-ink-2">
            {preview ||
              (isUri
                ? "a resolved sip: URI once the fields are complete"
                : "a sip: URI using the agent SIP domain when the field is blank")}
          </span>
        </p>
      </div>
    );
  }

  const number = destination.phone?.number ?? "";
  return (
    <VoiceField id={`${idPrefix}-phone`} label="Phone number" error={errors.number}>
      <Input
        id={`${idPrefix}-phone`}
        fieldSize="sm"
        value={number}
        placeholder="+60123456789"
        inputMode="tel"
        aria-invalid={Boolean(errors.number)}
        onChange={(event) => onChange({ type: "phone", phone: { number: event.target.value } })}
      />
    </VoiceField>
  );
};

const FallbackDestination = ({
  idPrefix,
  rule,
  error,
  defaultSipDomain,
  onChange,
}: {
  idPrefix: string;
  rule: VoiceEscalationRule;
  error?: string;
  defaultSipDomain: string;
  onChange: (destination: VoiceEscalationDestination | undefined) => void;
}) => {
  const fallback = rule.fallbackDestination;
  const defaultFallbackType: VoiceEscalationDestinationType =
    rule.type === "phone" ? "sip" : "phone";
  const fallbackErrors = fallback ? getDestinationErrors(fallback, defaultSipDomain) : {};

  return (
    <div className="space-y-2 rounded-md border border-dashed border-line p-2.5">
      <label className="flex items-center justify-between gap-3 text-hint text-ink-2">
        Fallback destination
        <Switch
          size="sm"
          checked={Boolean(fallback)}
          onCheckedChange={(checked) =>
            onChange(checked ? emptyDestination(defaultFallbackType) : undefined)
          }
          aria-label="Add a fallback destination"
        />
      </label>

      {fallback && (
        <div className="space-y-2">
          <VoiceField id={`${idPrefix}-fallback-type`} label="Fallback type">
            <Select
              value={fallback.type}
              onValueChange={(value) =>
                onChange(withFallbackType(fallback, value === "sip" ? "sip" : "phone"))
              }
            >
              <SelectTrigger
                id={`${idPrefix}-fallback-type`}
                size="sm"
                aria-label="Fallback destination type"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="phone">Phone number</SelectItem>
                <SelectItem value="sip">SIP warm transfer</SelectItem>
              </SelectContent>
            </Select>
          </VoiceField>
          <DestinationFields
            idPrefix={`${idPrefix}-fallback`}
            destination={fallback}
            errors={fallbackErrors}
            defaultSipDomain={defaultSipDomain}
            onChange={onChange}
          />
          {error && (
            <p role="alert" className="text-hint text-bad">
              {error}
            </p>
          )}
        </div>
      )}
    </div>
  );
};

const EscalationFallbackFields = () => {
  const { field: fallbackField } = useController({ name: VOICE_FIELDS.escalationFallback });
  const { field: messageField } = useController({ name: VOICE_FIELDS.escalationFallbackMessage });
  const fallback = typeof fallbackField.value === "string" ? fallbackField.value : "reprompt";
  const id = useId();

  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <VoiceField id={`${id}-fallback`} label="If nobody answers">
        <Select value={fallback} onValueChange={fallbackField.onChange}>
          <SelectTrigger id={`${id}-fallback`} size="sm" aria-label="Spoken fallback">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="reprompt">Keep helping the caller</SelectItem>
            <SelectItem value="message">Play a closing message</SelectItem>
            <SelectItem value="end">End the call</SelectItem>
          </SelectContent>
        </Select>
      </VoiceField>
      {fallback === "message" && (
        <VoiceField id={`${id}-message`} label="Closing message">
          <Input
            id={`${id}-message`}
            fieldSize="sm"
            value={typeof messageField.value === "string" ? messageField.value : ""}
            maxLength={VOICE_ESCALATION_LIMITS.maxFallbackMessageLength}
            placeholder="A team member will call you back shortly."
            onChange={messageField.onChange}
          />
        </VoiceField>
      )}
    </div>
  );
};

const VoiceField = ({
  id,
  label,
  error,
  children,
}: {
  id: string;
  label: string;
  error?: string;
  children: ReactNode;
}) => (
  <div className="space-y-1">
    <label htmlFor={id} className="block text-hint font-medium text-ink-2">
      {label}
    </label>
    {children}
    {error && (
      <p role="alert" className="text-hint text-bad">
        {error}
      </p>
    )}
  </div>
);
