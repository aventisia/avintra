import { Input, Switch, Textarea } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { FieldHelpPopover } from "@avplatform/ui/form";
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
  getLastFallbackEmailErrors,
  hasUnreadableEscalationRules,
  isValidEscalationEmail,
  readEscalationRules,
  resolveSipCallTo,
} from "../utils/voice-builder.util";
import { VoiceField } from "./VoiceField";
import { VoiceStage } from "./VoiceStage";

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

/** Handover tab stage: the ordered escalation destinations a caller can be transferred to. */
export const VoiceEscalationStage = () => {
  const { setValue, formState } = useFormContext();
  const readOnly = formState.disabled;
  const { field: enabledField } = useController({ name: VOICE_FIELDS.escalationEnabled });
  const { field: rulesField } = useController({ name: VOICE_FIELDS.escalationRules });
  const enabled = enabledField.value === true;

  const [storedRules, legacyDestination, legacyCondition, lastFallbackEnabled, lastFallbackEmail] =
    useWatch({
      name: [
        VOICE_FIELDS.escalationRules,
        VOICE_FIELDS.escalationDestination,
        VOICE_FIELDS.escalationCondition,
        VOICE_FIELDS.escalationLastFallbackEnabled,
        VOICE_FIELDS.escalationLastFallbackEmail,
      ],
    });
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
    if (readOnly) return;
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
  const isReady =
    rules.length > 0 &&
    rules.every((rule) => Object.keys(getEscalationRuleErrors(rule)).length === 0) &&
    (lastFallbackEnabled !== true || isValidEscalationEmail(String(lastFallbackEmail ?? "")));

  const addButton = (
    <Button
      type="button"
      variant="outline"
      size="sm"
      disabled={readOnly || !canAddRule}
      onClick={() => writeRules([...rules, createEscalationRule(rules)])}
    >
      {canAddRule && <PlusIcon aria-hidden="true" className="mr-1.5 size-3.5" />}
      {canAddRule ? "Add rule" : `Up to ${VOICE_ESCALATION_LIMITS.maxRules} rules`}
    </Button>
  );

  return (
    <VoiceStage
      Icon={PhoneCallIcon}
      tone="magenta"
      role="Transfers"
      title="Escalation to a person"
      description="Transfer the caller by phone or SIP."
      mark={!enabled ? "idle" : isReady ? "ready" : "todo"}
      aside={
        <span className="flex shrink-0 items-center gap-1.5">
          <FieldHelpPopover content="The agent picks the rule whose condition matches the call, or the first rule when none does. A tenant admin sets up Twilio once in Workspace settings; SIP destinations without a domain use the tenant's." />
          <Switch
            size="sm"
            checked={enabled}
            onCheckedChange={(checked) => {
              if (readOnly) return;
              enabledField.onChange(checked);
            }}
            disabled={readOnly}
            aria-label="Enable escalation"
          />
        </span>
      }
    >
      <div className={cn("space-y-3", !enabled && "hidden")}>
        {hasUnreadableEscalationRules(storedRules) && (
          <p role="alert" className="rounded-md border border-bad/40 px-3 py-2 text-hint text-bad">
            Saved escalation rules could not be read. Add a rule to replace them.
          </p>
        )}
        {rules.length === 0 ? (
          <div className="flex items-center gap-3 rounded-md border border-dashed border-line-strong/60 px-3 py-2.5">
            <p className="min-w-0 flex-1 text-hint text-muted-foreground">No rules yet.</p>
            {addButton}
          </div>
        ) : (
          <>
            <ol aria-label="Escalation rules" className="space-y-3">
              {rules.map((rule, index) => (
                <VoiceEscalationRuleEditor
                  key={rule.id}
                  rule={rule}
                  index={index}
                  count={rules.length}
                  onChange={(next) => updateRule(index, next)}
                  onMove={(offset) => moveRule(index, offset)}
                  onRemove={() => writeRules(rules.filter((_, position) => position !== index))}
                  disabled={readOnly}
                />
              ))}
            </ol>
            {addButton}
          </>
        )}

        <EscalationFallbackFields disabled={readOnly} />
        <LastFallbackFields disabled={readOnly} />
      </div>
    </VoiceStage>
  );
};

type EscalationSwitchRowProps = {
  label: string;
  /** Explanation shown in the info popover instead of under the label. */
  help: string;
  /** Short inline note naming what the switch depends on. */
  hint?: string;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  switchLabel: string;
  disabled?: boolean;
  /** Fields shown under the row while the switch is on. */
  children?: ReactNode;
};

const EscalationSwitchRow = ({
  label,
  help,
  hint,
  checked,
  onCheckedChange,
  switchLabel,
  disabled,
  children,
}: EscalationSwitchRowProps) => (
  <div className="space-y-2 rounded-md border border-line bg-surface px-3 py-2">
    <div className="flex items-center justify-between gap-4">
      <span className="flex min-w-0 items-center gap-0.5 text-[13px]/[18px] font-medium text-ink">
        <span className="truncate">{label}</span>
        <FieldHelpPopover content={help} />
        {hint && <span className="ml-2 text-hint font-normal text-muted-foreground">{hint}</span>}
      </span>
      <Switch
        size="sm"
        checked={checked}
        onCheckedChange={(next) => {
          if (disabled) return;
          onCheckedChange(next);
        }}
        disabled={disabled}
        aria-label={switchLabel}
      />
    </div>
    {checked && children}
  </div>
);

type RuleEditorProps = {
  rule: VoiceEscalationRule;
  index: number;
  count: number;
  onChange: (rule: VoiceEscalationRule) => void;
  onMove: (offset: number) => void;
  onRemove: () => void;
  disabled?: boolean;
};

const VoiceEscalationRuleEditor = ({
  rule,
  index,
  count,
  onChange,
  onMove,
  onRemove,
  disabled,
}: RuleEditorProps) => {
  const id = useId();
  const errors = getEscalationRuleErrors(rule);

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
            disabled={disabled || index === 0}
            onClick={() => onMove(-1)}
          >
            <ArrowUpIcon aria-hidden="true" className="size-3.5" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            aria-label={`Move rule ${index + 1} down`}
            disabled={disabled || index === count - 1}
            onClick={() => onMove(1)}
          >
            <ArrowDownIcon aria-hidden="true" className="size-3.5" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            aria-label={`Remove rule ${index + 1}`}
            disabled={disabled}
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
            disabled={disabled}
            aria-invalid={Boolean(errors.label)}
            onChange={(event) => onChange({ ...rule, label: event.target.value })}
          />
        </VoiceField>
        <VoiceField id={`${id}-type`} label="Destination">
          <Select
            value={rule.type}
            onValueChange={(value) => {
              if (disabled) return;
              onChange(withDestinationType(rule, value === "sip" ? "sip" : "phone"));
            }}
          >
            <SelectTrigger
              id={`${id}-type`}
              size="sm"
              aria-label="Destination type"
              disabled={disabled}
            >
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
          disabled={disabled}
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
        disabled={disabled}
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
        disabled={disabled}
        onChange={(destination) => onChange({ ...rule, fallbackDestination: destination })}
      />
    </li>
  );
};

type DestinationFieldsProps = {
  idPrefix: string;
  destination: VoiceEscalationDestination;
  errors: VoiceEscalationRuleErrors;
  onChange: (destination: VoiceEscalationDestination) => void;
  disabled?: boolean;
};

const DestinationFields = ({
  idPrefix,
  destination,
  errors,
  onChange,
  disabled,
}: DestinationFieldsProps) => {
  if (destination.type === "sip") {
    const sip = destination.sip ?? { ...EMPTY_SIP };
    const preview = resolveSipCallTo(sip);
    const isUri = sip.targetType === "uri";

    return (
      <div className="space-y-2">
        <div className="grid gap-2 sm:grid-cols-2">
          <VoiceField id={`${idPrefix}-sip-type`} label="Target type">
            <Select
              value={sip.targetType}
              onValueChange={(value) => {
                if (disabled) return;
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
              <SelectTrigger
                id={`${idPrefix}-sip-type`}
                size="sm"
                aria-label="SIP target type"
                disabled={disabled}
              >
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
              disabled={disabled}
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
              disabled={disabled || isUri}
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
                disabled={disabled}
                aria-invalid={Boolean(errors.dtmf)}
                onChange={(event) =>
                  onChange({ type: "sip", sip: { ...sip, dtmf: event.target.value } })
                }
              />
            </VoiceField>
          )}
        </div>

        {preview ? (
          <p className="text-hint text-muted-foreground">
            Dials <span className="font-mono text-ink-2">{preview}</span>
          </p>
        ) : (
          !isUri &&
          !sip.sipDomain.trim() && (
            <p className="text-hint text-muted-foreground">Uses the tenant SIP domain.</p>
          )
        )}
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
        disabled={disabled}
        aria-invalid={Boolean(errors.number)}
        onChange={(event) => onChange({ type: "phone", phone: { number: event.target.value } })}
      />
    </VoiceField>
  );
};

const FallbackDestination = ({
  idPrefix,
  rule,
  disabled,
  onChange,
}: {
  idPrefix: string;
  rule: VoiceEscalationRule;
  disabled?: boolean;
  onChange: (destination: VoiceEscalationDestination | undefined) => void;
}) => {
  const fallback = rule.fallbackDestination;
  const defaultFallbackType: VoiceEscalationDestinationType =
    rule.type === "phone" ? "sip" : "phone";
  const fallbackErrors = fallback ? getDestinationErrors(fallback) : {};

  return (
    <EscalationSwitchRow
      label="Fallback destination"
      help="Dialed when the destination above does not answer."
      checked={Boolean(fallback)}
      onCheckedChange={(checked) =>
        onChange(checked ? emptyDestination(defaultFallbackType) : undefined)
      }
      switchLabel="Add a fallback destination"
      disabled={disabled}
    >
      {fallback && (
        <div className="space-y-2">
          <VoiceField id={`${idPrefix}-fallback-type`} label="Type">
            <Select
              value={fallback.type}
              onValueChange={(value) => {
                if (disabled) return;
                onChange(withFallbackType(fallback, value === "sip" ? "sip" : "phone"));
              }}
            >
              <SelectTrigger
                id={`${idPrefix}-fallback-type`}
                size="sm"
                aria-label="Fallback destination type"
                disabled={disabled}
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
            disabled={disabled}
            onChange={onChange}
          />
        </div>
      )}
    </EscalationSwitchRow>
  );
};

const EscalationFallbackFields = ({ disabled }: { disabled?: boolean }) => {
  const { field: fallbackField } = useController({ name: VOICE_FIELDS.escalationFallback });
  const { field: messageField } = useController({ name: VOICE_FIELDS.escalationFallbackMessage });
  const fallback = typeof fallbackField.value === "string" ? fallbackField.value : "reprompt";
  const id = useId();

  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <VoiceField id={`${id}-fallback`} label="If nobody answers">
        <Select
          value={fallback}
          onValueChange={(value) => {
            if (disabled) return;
            fallbackField.onChange(value);
          }}
        >
          <SelectTrigger
            id={`${id}-fallback`}
            size="sm"
            aria-label="Spoken fallback"
            disabled={disabled}
          >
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
            disabled={disabled}
            onChange={messageField.onChange}
          />
        </VoiceField>
      )}
    </div>
  );
};

const LastFallbackFields = ({ disabled }: { disabled?: boolean }) => {
  const { field: enabledField } = useController({
    name: VOICE_FIELDS.escalationLastFallbackEnabled,
  });
  const { field: emailField } = useController({ name: VOICE_FIELDS.escalationLastFallbackEmail });
  const enabled = enabledField.value === true;
  const email = typeof emailField.value === "string" ? emailField.value : "";
  const errors = enabled ? getLastFallbackEmailErrors(email) : {};
  const id = useId();

  return (
    <EscalationSwitchRow
      label="Last fallback"
      help="When every destination fails, the agent emails a support case to this address. Select the Send Email tool on the Tools tab so it can send."
      hint="Needs the Send Email tool"
      checked={enabled}
      onCheckedChange={(checked) => {
        if (disabled) return;
        enabledField.onChange(checked);
      }}
      switchLabel="Enable last fallback"
      disabled={disabled}
    >
      <VoiceField id={`${id}-last-fallback-email`} label="Support team email" error={errors.email}>
        <Input
          id={`${id}-last-fallback-email`}
          type="email"
          fieldSize="sm"
          value={email}
          maxLength={VOICE_ESCALATION_LIMITS.maxLastFallbackEmailLength}
          placeholder="example@company.com"
          disabled={disabled}
          aria-invalid={Boolean(errors.email)}
          onChange={(event) => emailField.onChange(event.target.value)}
        />
      </VoiceField>
    </EscalationSwitchRow>
  );
};
