import {
  hasRedactionModel,
  redactionCategoryCount,
} from "@/utils/voice-redaction/voice-redaction.util";
import {
  VOICE_WEBHOOK_SECRET_MIN_LENGTH,
  VOICE_WEBHOOK_SECRET_REFERENCE_MESSAGE,
  isVoiceWebhookHttpsUrl,
  isVoiceWebhookSecretReference,
  isVoiceWebhookSecretValid,
} from "@/utils/voice-webhook/voice-webhook.util";

import {
  VOICE_ENGINE_MODEL_FIELDS,
  VOICE_ESCALATION_LIMITS,
  VOICE_FIELDS,
} from "../constants/voice-builder.constant";
import type {
  VoiceAgentTemplate,
  VoiceEngineMode,
  VoiceEngineStepId,
  VoiceEscalationDestination,
  VoiceEscalationDestinationType,
  VoiceEscalationRule,
  VoiceEscalationRuleErrors,
  VoiceLastFallbackErrors,
  VoicePhoneDestination,
  VoicePromptStageId,
  VoiceReadinessCheck,
  VoiceSipDestination,
  VoiceSipTargetType,
  VoiceStageMark,
} from "../types/voice-builder.type";
import {
  getAnalysisFieldErrors,
  readAnalysisCriteria,
  readAnalysisFields,
  readAnalysisResults,
} from "./voice-analysis.util";

type FormValues = Record<string, unknown>;

const VARIABLE_PATTERN = /\{\{\s*([\w.-]+)\s*\}\}/g;

const hasText = (value: unknown) => typeof value === "string" && value.trim().length > 0;

const readKey = (value: unknown, key: string) =>
  typeof value === "object" && value !== null ? (value as FormValues)[key] : undefined;

/** Names of the dynamic variables the agent can fill. */
export const getDefinedVariables = (values: FormValues): string[] => {
  const variables = values[VOICE_FIELDS.variables];
  if (typeof variables !== "object" || variables === null || Array.isArray(variables)) return [];
  return Object.keys(variables);
};

/** Distinct `{{name}}` placeholders the texts use. */
export const findPlaceholders = (texts: unknown[]): string[] => {
  const text = texts.filter(hasText).join("\n");
  return [...new Set([...text.matchAll(VARIABLE_PATTERN)].map((match) => match[1]))];
};

const getPlaceholders = (values: FormValues, fields: string[]): string[] =>
  findPlaceholders(fields.map((name) => values[name]));

/** Distinct `{{name}}` placeholders a template's prompt and introduction use. */
export const getTemplateVariables = (template: VoiceAgentTemplate): string[] =>
  findPlaceholders([template.goal, template.role, template.instructions, template.introduction]);

/** Distinct `{{name}}` placeholders used in the persona, instructions, and introduction. */
export const getUsedVariables = (values: FormValues): string[] =>
  getPlaceholders(values, [
    VOICE_FIELDS.goal,
    VOICE_FIELDS.role,
    VOICE_FIELDS.instructions,
    VOICE_FIELDS.introduction,
  ]);

/** `{{name}}` placeholders the persona (goal and role) uses. */
export const getPersonaVariables = (values: FormValues): string[] =>
  getPlaceholders(values, [VOICE_FIELDS.goal, VOICE_FIELDS.role]);

/** `{{name}}` placeholders the instructions use. */
export const getInstructionVariables = (values: FormValues): string[] =>
  getPlaceholders(values, [VOICE_FIELDS.instructions]);

/** `{{name}}` placeholders used in the prompt that no variable defines. */
export const getUndefinedVariables = (values: FormValues): string[] => {
  const defined = new Set(getDefinedVariables(values));
  return getUsedVariables(values).filter((name) => !defined.has(name));
};

/** `{{name}}` placeholders used in the prompt that are undefined or have a blank value. */
export const getUnfilledVariables = (values: FormValues): string[] => {
  const variables = values[VOICE_FIELDS.variables];
  return getUsedVariables(values).filter((name) => !hasText(readKey(variables, name)));
};

const formatList = (items: string[]) =>
  items.length > 1
    ? `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`
    : (items[0] ?? "");

/** Turns typed text into a placeholder name the runtime resolves: letters, digits, `_`, and `.`. */
export const toVariableName = (text: string) =>
  text
    .replace(/[{}]/g, "")
    .replace(/[\s-]+/g, "_")
    .replace(/[^\w.]/g, "");

export const isPersonaEmpty = (values: FormValues) =>
  ![VOICE_FIELDS.goal, VOICE_FIELDS.role, VOICE_FIELDS.instructions].some((name) =>
    hasText(values[name]),
  );

const hasProviderModel = (value: unknown) =>
  hasText(readKey(value, "provider")) && hasText(readKey(value, "model"));

/** Model fields of the engine that is not selected, cleared so a save keeps one engine's config. */
export const getInactiveEngineModelFields = (mode: VoiceEngineMode) =>
  VOICE_ENGINE_MODEL_FIELDS[mode === "realtime" ? "pipeline" : "realtime"];

type ResettableForm = {
  getValues: (name: string) => unknown;
  setValue: (
    name: string,
    value: unknown,
    options?: { shouldDirty?: boolean; shouldValidate?: boolean },
  ) => void;
};

/** Empties the unselected engine's provider, model, and credential; its voice stays. */
export const resetInactiveEngineModels = (form: ResettableForm): boolean => {
  const mode = form.getValues(VOICE_FIELDS.engineMode) as VoiceEngineMode | undefined;
  if (mode !== "pipeline" && mode !== "realtime") return false;
  let didClear = false;
  for (const name of getInactiveEngineModelFields(mode)) {
    const config = form.getValues(name);
    if (
      !hasText(readKey(config, "provider")) &&
      !hasText(readKey(config, "model")) &&
      !hasText(readKey(config, "credential_name"))
    )
      continue;
    for (const key of ["provider", "model", "credential_name"]) {
      form.setValue(`${name}.${key}`, "", { shouldDirty: true, shouldValidate: false });
    }
    didClear = true;
  }
  return didClear;
};

/** Whether each pipeline step (hear, think, speak) has the models it needs. */
export const getEngineStepReadiness = (values: FormValues): Record<VoiceEngineStepId, boolean> => ({
  speechToText: hasText(readKey(values[VOICE_FIELDS.speechToText], "model")),
  languageModel: hasProviderModel(values[VOICE_FIELDS.languageModel]),
  voice:
    hasText(readKey(values[VOICE_FIELDS.textToSpeech], "model")) &&
    hasText(readKey(values[VOICE_FIELDS.pipelineVoiceConfig], "voice")),
});

/** Each Prompt stage's mark: to do when it blocks the tab, ready when filled, idle when optional and empty. */
export const getPromptStageMarks = (
  values: FormValues,
): Record<VoicePromptStageId, VoiceStageMark> => {
  const hasGoal = hasText(values[VOICE_FIELDS.goal]);
  const hasInstructions = hasText(values[VOICE_FIELDS.instructions]);
  const isBlocked = !hasGoal && !hasInstructions;
  const hasRoleOrGoal = hasGoal || hasText(values[VOICE_FIELDS.role]);
  const needsIntroduction =
    values[VOICE_FIELDS.firstSpeaker] === "ai" && !hasText(values[VOICE_FIELDS.introduction]);

  const getVariablesMark = (): VoiceStageMark => {
    if (getUnfilledVariables(values).length > 0) return "todo";
    return getDefinedVariables(values).length > 0 ? "ready" : "idle";
  };

  return {
    persona: isBlocked ? "todo" : hasRoleOrGoal ? "ready" : "idle",
    instructions: isBlocked ? "todo" : hasInstructions ? "ready" : "idle",
    opening: needsIntroduction ? "todo" : "ready",
    variables: getVariablesMark(),
  };
};

/** Whether the realtime model has a provider, a model, the credential it uses, and a voice. */
export const isRealtimeReady = (values: FormValues) =>
  hasProviderModel(values[VOICE_FIELDS.realtimeModel]) &&
  hasText(readKey(values[VOICE_FIELDS.realtimeModel], "credential_name")) &&
  hasText(readKey(values[VOICE_FIELDS.realtimeVoiceConfig], "voice"));

const getEngineReadiness = (values: FormValues) => {
  if (values[VOICE_FIELDS.engineMode] === "realtime")
    return {
      hint: "Pick a realtime provider, a model, the credential it uses, and a voice.",
      isReady: isRealtimeReady(values),
    };

  const steps = getEngineStepReadiness(values);
  if (!steps.languageModel) return { hint: "Pick a language model.", isReady: false };
  if (!steps.speechToText || !steps.voice)
    return {
      hint: "Pick speech-to-text and text-to-speech models, and a voice.",
      isReady: false,
    };
  return { hint: "", isReady: true };
};

const getPromptReadiness = (values: FormValues) => {
  if (!hasText(values[VOICE_FIELDS.goal]) && !hasText(values[VOICE_FIELDS.instructions]))
    return { hint: "Add a goal or instructions.", isReady: false };
  if (values[VOICE_FIELDS.firstSpeaker] === "ai" && !hasText(values[VOICE_FIELDS.introduction]))
    return { hint: "Write what the agent says first.", isReady: false };
  const unfilled = getUnfilledVariables(values);
  if (unfilled.length > 0)
    return {
      hint: `Give ${formatList(unfilled.map((name) => `{{${name}}}`))} a value under Dynamic variables.`,
      isReady: false,
    };
  return { hint: "", isReady: true };
};

/** Whether the transcript webhook is enabled with an HTTPS URL and a valid signing secret. */
export const isVoiceWebhookConfigured = (values: FormValues): boolean =>
  values[VOICE_FIELDS.transcriptWebhookEnabled] === true &&
  isVoiceWebhookHttpsUrl(values[VOICE_FIELDS.transcriptWebhookUrl]) &&
  isVoiceWebhookSecretValid(values[VOICE_FIELDS.transcriptWebhookSecret]);

const getPrivacyReadiness = (values: FormValues) => {
  const redactionEnabled =
    values[VOICE_FIELDS.redactionTranscriptEnabled] === true ||
    values[VOICE_FIELDS.redactionRecordingEnabled] === true;
  if (redactionEnabled && redactionCategoryCount(values[VOICE_FIELDS.redactionCategories]) > 0) {
    if (!hasRedactionModel(values[VOICE_FIELDS.redactionModel]))
      return { hint: "Pick an AI redaction model.", isReady: false };
  }

  if (values[VOICE_FIELDS.transcriptWebhookEnabled] === true) {
    const url = values[VOICE_FIELDS.transcriptWebhookUrl];
    if (!hasText(url)) return { hint: "Add a transcript webhook URL.", isReady: false };
    if (!isVoiceWebhookHttpsUrl(url))
      return { hint: "Enter a valid HTTPS webhook URL.", isReady: false };
  }

  const secret = values[VOICE_FIELDS.transcriptWebhookSecret];
  if (isVoiceWebhookSecretReference(secret))
    return { hint: VOICE_WEBHOOK_SECRET_REFERENCE_MESSAGE, isReady: false };
  if (!isVoiceWebhookSecretValid(secret))
    return {
      hint: `Signing secret must be at least ${VOICE_WEBHOOK_SECRET_MIN_LENGTH} characters.`,
      isReady: false,
    };

  return { hint: "", isReady: true };
};

const getAnalysisReadiness = (values: FormValues) => {
  if (values[VOICE_FIELDS.analysisEnabled] !== true) return { hint: "", isReady: true };

  const results = readAnalysisResults(values[VOICE_FIELDS.analysisResults]);
  const criteria = readAnalysisCriteria(values[VOICE_FIELDS.analysisCriteria]);
  const fields = readAnalysisFields(values[VOICE_FIELDS.analysisFields]);

  if (!hasProviderModel(values[VOICE_FIELDS.analysisModel]))
    return { hint: "Pick an analysis model.", isReady: false };
  if (results.length + criteria.length + fields.length === 0)
    return {
      hint: "Select a result, or add a success criterion or custom field.",
      isReady: false,
    };
  if (criteria.some(({ statement }) => !statement.trim()))
    return { hint: "Write a statement for every success criterion.", isReady: false };
  if (fields.some((field) => Object.keys(getAnalysisFieldErrors(field, fields)).length > 0))
    return { hint: "Finish every custom field.", isReady: false };
  return { hint: "", isReady: true };
};

/** Every required setup check in tab order, each with the hint for its first unmet step. */
export const getVoiceReadiness = (values: FormValues): VoiceReadinessCheck[] => {
  return [
    { section: "prompt", label: "Prompt", ...getPromptReadiness(values) },
    { section: "engine", label: "Engine", ...getEngineReadiness(values) },
    { section: "privacy", label: "Privacy", ...getPrivacyReadiness(values) },
    { section: "analysis", label: "Analysis", ...getAnalysisReadiness(values) },
  ];
};

/** Required checks the settings still fail, in tab order. */
export const getPendingVoiceChecks = (values: FormValues): VoiceReadinessCheck[] =>
  getVoiceReadiness(values).filter((check) => !check.isReady);

/** Readable list of sections, e.g. "Prompt and Engine". */
export const formatPendingSections = (checks: VoiceReadinessCheck[]) =>
  formatList(checks.map((check) => check.label));

const LEGACY_ESCALATION_RULE_ID = "legacy";
const LEGACY_ESCALATION_CONDITION = "The caller asks for a person.";

const E164_PATTERN = /^\+[1-9]\d{6,14}$/;
const EMAIL_PATTERN = /^[^\s@,;<>()[\]]+@[^\s@,;<>()[\]]+\.[^\s@,;<>()[\]]+$/;
const SIP_DOMAIN_PATTERN =
  /^(?=.{1,200}$)([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$/;
const DTMF_PATTERN = /^[0-9*#w]*$/;
const SIP_EXTENSION_PATTERN = /^[A-Za-z0-9_.-]{1,32}$/;
const SIP_DID_PATTERN = /^\+?\d{3,15}$/;

const hasControlCharacter = (value: string): boolean => {
  for (const character of value) {
    const code = character.codePointAt(0) ?? 0;
    if (code <= 0x1f || (code >= 0x7f && code <= 0x9f)) return true;
  }
  return false;
};

const SIP_TARGET_TYPES: readonly VoiceSipTargetType[] = ["queue", "did", "extension", "uri"];

type FormRecord = Record<string, unknown>;

const isRecord = (value: unknown): value is FormRecord =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const readText = (value: unknown): string => (typeof value === "string" ? value.trim() : "");

const toSipTargetType = (value: unknown): VoiceSipTargetType =>
  SIP_TARGET_TYPES.find((type) => type === readText(value).toLowerCase()) ?? "queue";

/** Reports whether a value is an E.164 phone number, as the backend requires. */
export const isE164Number = (value: string): boolean => E164_PATTERN.test(value.trim());

/** Reports whether a value is a single valid support team email address. */
export const isValidEscalationEmail = (value: string): boolean => {
  const email = value.trim();
  return (
    email.length > 0 &&
    email.length <= VOICE_ESCALATION_LIMITS.maxLastFallbackEmailLength &&
    !hasControlCharacter(email) &&
    EMAIL_PATTERN.test(email)
  );
};

/** Inline error for the Last Fallback support team email, mirroring backend publish validation. */
export const getLastFallbackEmailErrors = (email: string): VoiceLastFallbackErrors => {
  const value = email.trim();
  if (!value) return { email: "Enter the support team email address." };
  if (value.length > VOICE_ESCALATION_LIMITS.maxLastFallbackEmailLength) {
    return {
      email: `Keep the email address within ${VOICE_ESCALATION_LIMITS.maxLastFallbackEmailLength} characters.`,
    };
  }
  if (!isValidEscalationEmail(value)) {
    return { email: "Enter a valid email address, for example example@company.com." };
  }
  return {};
};

/** Reports whether a value is a Twilio SIP domain, as the backend requires. */
export const isValidSipDomain = (value: string): boolean => SIP_DOMAIN_PATTERN.test(value.trim());

/** Reports whether a value is a DTMF sequence of digits, `*`, `#`, and `w` pauses. */
export const isValidDtmf = (value: string): boolean =>
  value.length <= VOICE_ESCALATION_LIMITS.maxDtmfLength && DTMF_PATTERN.test(value);

const isValidSipUri = (value: string): boolean => {
  try {
    const uri = new URL(value.trim());
    return uri.protocol === "sip:" || uri.protocol === "sips:";
  } catch {
    return false;
  }
};

/** The SIP URI the runtime dials, or an empty string while the target is incomplete. */
export const resolveSipCallTo = (sip: VoiceSipDestination): string => {
  const value = sip.targetValue.trim();
  if (!value) return "";
  if (sip.targetType === "uri") return isValidSipUri(value) ? value : "";
  if (sip.targetType === "did" && !SIP_DID_PATTERN.test(value)) return "";
  if (sip.targetType !== "did" && !SIP_EXTENSION_PATTERN.test(value)) return "";

  const domain = sip.sipDomain.trim();
  if (!isValidSipDomain(domain)) return "";
  return `sip:${sip.targetType === "did" ? value.replace(/^\+/, "") : value}@${domain}`;
};

const readDestination = (value: unknown): VoiceEscalationDestination | null => {
  if (!isRecord(value)) return null;

  const type: VoiceEscalationDestinationType =
    readText(value.type).toLowerCase() === "sip" ? "sip" : "phone";
  const destination: VoiceEscalationDestination = { type };
  if (isRecord(value.phone)) {
    destination.phone = { number: readText(value.phone.number) };
  }
  if (isRecord(value.sip)) {
    destination.sip = {
      targetType: toSipTargetType(value.sip.targetType),
      targetValue: readText(value.sip.targetValue),
      sipDomain: readText(value.sip.sipDomain),
      dtmf: readText(value.sip.dtmf),
    };
  }
  return destination;
};

const readRule = (value: unknown, index: number): VoiceEscalationRule | null => {
  if (!isRecord(value)) return null;

  const type: VoiceEscalationDestinationType =
    readText(value.type).toLowerCase() === "sip" ? "sip" : "phone";
  const rule: VoiceEscalationRule = {
    id: readText(value.id) || `rule-${index + 1}`,
    type,
    label: readText(value.label),
    condition: readText(value.condition),
  };

  if (isRecord(value.phone)) {
    rule.phone = { number: readText(value.phone.number) };
  }
  if (isRecord(value.sip)) {
    rule.sip = {
      targetType: toSipTargetType(value.sip.targetType),
      targetValue: readText(value.sip.targetValue),
      sipDomain: readText(value.sip.sipDomain),
      dtmf: readText(value.sip.dtmf),
    };
  }

  const fallback = readDestination(value.fallbackDestination);
  if (fallback) rule.fallbackDestination = fallback;

  return rule;
};

const parseRulesValue = (value: unknown): unknown[] | null => {
  if (Array.isArray(value)) return value;
  if (typeof value !== "string" || !value.trim()) return null;

  try {
    const parsed: unknown = JSON.parse(value);
    return Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
};

/** Whether the stored rules value is unreadable and must not be overwritten. */
export const hasUnreadableEscalationRules = (value: unknown): boolean =>
  typeof value === "string" && value.trim().length > 0 && parseRulesValue(value) === null;

/**
 * The escalation rules to edit: the stored array, or one phone rule synthesized
 * from the legacy single-destination keys of an older flow.
 */
export const readEscalationRules = (values: FormValues): VoiceEscalationRule[] => {
  const storedValue = values[VOICE_FIELDS.escalationRules];
  if (hasUnreadableEscalationRules(storedValue)) return [];

  const stored = parseRulesValue(storedValue);
  if (stored && stored.length > 0) {
    return stored
      .map((rule, index) => readRule(rule, index))
      .filter((rule): rule is VoiceEscalationRule => rule !== null);
  }

  if (values[VOICE_FIELDS.escalationEnabled] !== true) return [];

  const destination = readText(values[VOICE_FIELDS.escalationDestination]);
  if (!destination) return [];

  return [
    {
      id: LEGACY_ESCALATION_RULE_ID,
      type: "phone",
      label: "Escalation",
      condition: readText(values[VOICE_FIELDS.escalationCondition]) || LEGACY_ESCALATION_CONDITION,
      phone: { number: destination },
    },
  ];
};

const toStoredDestination = (destination: VoiceEscalationDestination) =>
  destination.type === "sip"
    ? {
        type: "sip",
        sip: {
          targetType: destination.sip?.targetType ?? "queue",
          targetValue: destination.sip?.targetValue.trim() ?? "",
          ...(destination.sip?.sipDomain.trim()
            ? { sipDomain: destination.sip.sipDomain.trim() }
            : {}),
          ...(destination.sip?.dtmf.trim() ? { dtmf: destination.sip.dtmf.trim() } : {}),
        },
      }
    : { type: "phone", phone: { number: destination.phone?.number.trim() ?? "" } };

/** One rule in the stored shape; the unused destination type's values are omitted. */
export const toStoredEscalationRule = (rule: VoiceEscalationRule) => ({
  id: rule.id,
  type: rule.type,
  label: rule.label.trim(),
  condition: rule.condition.trim(),
  ...(rule.type === "sip"
    ? {
        sip: {
          targetType: rule.sip?.targetType ?? "queue",
          targetValue: rule.sip?.targetValue.trim() ?? "",
          ...(rule.sip?.sipDomain.trim() ? { sipDomain: rule.sip.sipDomain.trim() } : {}),
          ...(rule.sip?.dtmf.trim() ? { dtmf: rule.sip.dtmf.trim() } : {}),
        },
      }
    : { phone: { number: rule.phone?.number.trim() ?? "" } }),
  ...(rule.fallbackDestination
    ? { fallbackDestination: toStoredDestination(rule.fallbackDestination) }
    : {}),
});

type EscalationForm = {
  getValues: (name?: string) => unknown;
  setValue: (
    name: string,
    value: unknown,
    options?: { shouldDirty?: boolean; shouldValidate?: boolean },
  ) => void;
};

/**
 * Writes the rules array and mirrors rule 0 into the legacy destination and
 * condition keys, so a rollback to the previous release still reads a valid
 * single-destination config. Legacy keys are never deleted, only emptied when
 * no rule is left.
 */
export const syncEscalationRules = (form: EscalationForm): void => {
  const values = form.getValues() as FormValues;
  // IMPORTANT NOTE: a corrupt stored array is the only copy of the person's rules,
  // so leave it untouched until they replace it from the card.
  if (hasUnreadableEscalationRules(values[VOICE_FIELDS.escalationRules])) return;

  const rules = readEscalationRules(values);

  const stored = rules.map(toStoredEscalationRule);
  if (JSON.stringify(values[VOICE_FIELDS.escalationRules]) !== JSON.stringify(stored)) {
    form.setValue(VOICE_FIELDS.escalationRules, stored, {
      shouldDirty: false,
      shouldValidate: false,
    });
  }

  // IMPORTANT NOTE: a disabled older flow may still carry a legacy destination the
  // previous release wrote; keep it hidden instead of clearing the rollback copy.
  if (values[VOICE_FIELDS.escalationEnabled] !== true && rules.length === 0) return;

  const first = rules[0];
  const destination = first?.type === "phone" ? (first.phone?.number.trim() ?? "") : "";
  for (const [name, value] of [
    [VOICE_FIELDS.escalationDestination, destination],
    [VOICE_FIELDS.escalationCondition, first?.condition.trim() ?? ""],
  ] as const) {
    if (readText(values[name]) === value) continue;
    form.setValue(name, value, { shouldDirty: false, shouldValidate: false });
  }
};

/** A fresh rule with a stable id, unique among the current rules. */
export const createEscalationRule = (rules: VoiceEscalationRule[]): VoiceEscalationRule => {
  let index = rules.length + 1;
  while (rules.some((rule) => rule.id === `rule-${index}`)) index += 1;
  return {
    id: `rule-${index}`,
    type: "phone",
    label: "",
    condition: "",
    phone: { number: "" },
  };
};

const getSipErrors = (sip: VoiceSipDestination): VoiceEscalationRuleErrors => {
  const errors: VoiceEscalationRuleErrors = {};
  const value = sip.targetValue.trim();

  if (!value) {
    errors.sipTargetValue =
      sip.targetType === "uri" ? "Enter the full SIP URI." : "Enter the queue, DID, or extension.";
  } else if (sip.targetType === "uri" && !isValidSipUri(value)) {
    errors.sipTargetValue = "The target must be a full sip: or sips: URI.";
  } else if (sip.targetType === "did" && !SIP_DID_PATTERN.test(value)) {
    errors.sipTargetValue = "A DID must contain 3 to 15 digits.";
  } else if (
    (sip.targetType === "queue" || sip.targetType === "extension") &&
    !SIP_EXTENSION_PATTERN.test(value)
  ) {
    errors.sipTargetValue = "Use 1 to 32 letters, digits, dots, dashes, or underscores.";
  }

  if (sip.targetType !== "uri" && sip.sipDomain.trim() && !isValidSipDomain(sip.sipDomain)) {
    errors.sipDomain = "Enter a valid domain, for example acme.sip.twilio.com.";
  }

  if (!isValidDtmf(sip.dtmf)) {
    errors.dtmf = `Use digits, * and #, with w pauses, up to ${VOICE_ESCALATION_LIMITS.maxDtmfLength} characters.`;
  }

  return errors;
};

/** Inline errors for one destination, mirroring the backend publish validation. */
export const getDestinationErrors = (
  destination: VoiceEscalationDestination,
): VoiceEscalationRuleErrors => {
  if (destination.type === "sip" && destination.sip) {
    return getSipErrors(destination.sip);
  }

  const number = destination.phone?.number.trim() ?? "";
  if (!number) return { number: "Enter the phone number." };
  if (!isE164Number(number)) return { number: "Use E.164 format, for example +60123456789." };
  return {};
};

/** Inline errors per field, mirroring the backend publish validation. */
export const getEscalationRuleErrors = (rule: VoiceEscalationRule): VoiceEscalationRuleErrors => {
  const errors: VoiceEscalationRuleErrors = {};

  if (rule.label.trim().length > VOICE_ESCALATION_LIMITS.maxLabelLength) {
    errors.label = `Keep the label within ${VOICE_ESCALATION_LIMITS.maxLabelLength} characters.`;
  }

  const condition = rule.condition.trim();
  if (!condition) {
    errors.condition = "Describe when the caller should be escalated.";
  } else if (condition.length > VOICE_ESCALATION_LIMITS.maxConditionLength) {
    errors.condition = `Keep the condition within ${VOICE_ESCALATION_LIMITS.maxConditionLength} characters.`;
  } else if (hasControlCharacter(condition)) {
    errors.condition = "Remove line breaks and control characters.";
  }

  Object.assign(
    errors,
    getDestinationErrors(
      rule.type === "sip"
        ? { type: "sip", sip: rule.sip }
        : { type: "phone", phone: rule.phone as VoicePhoneDestination },
    ),
  );

  if (rule.fallbackDestination) {
    const fallbackErrors = getDestinationErrors(rule.fallbackDestination);
    const fallbackMessage = Object.values(fallbackErrors)[0];
    if (fallbackMessage) errors.fallback = fallbackMessage;
  }

  return errors;
};
