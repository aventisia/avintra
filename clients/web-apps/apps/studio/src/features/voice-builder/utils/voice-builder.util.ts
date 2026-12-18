import {
  hasRedactionModel,
  redactionCategoryCount,
} from "@/utils/voice-redaction/voice-redaction.util";

import { VOICE_ENGINE_MODEL_FIELDS, VOICE_FIELDS } from "../constants/voice-builder.constant";
import type {
  VoiceAgentTemplate,
  VoiceEngineMode,
  VoiceEngineStepId,
  VoicePromptStageId,
  VoiceReadinessCheck,
  VoiceStageMark,
} from "../types/voice-builder.type";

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

const getPrivacyReadiness = (values: FormValues) => {
  const enabled =
    values[VOICE_FIELDS.redactionTranscriptEnabled] === true ||
    values[VOICE_FIELDS.redactionRecordingEnabled] === true;
  if (!enabled || redactionCategoryCount(values[VOICE_FIELDS.redactionCategories]) === 0)
    return { hint: "", isReady: true };
  if (!hasRedactionModel(values[VOICE_FIELDS.redactionModel]))
    return { hint: "Pick an AI redaction model.", isReady: false };
  return { hint: "", isReady: true };
};

/** Every required setup check in tab order, each with the hint for its first unmet step. */
export const getVoiceReadiness = (values: FormValues): VoiceReadinessCheck[] => {
  return [
    { section: "prompt", label: "Prompt", ...getPromptReadiness(values) },
    { section: "engine", label: "Engine", ...getEngineReadiness(values) },
    { section: "privacy", label: "Privacy", ...getPrivacyReadiness(values) },
  ];
};

/** Required checks the settings still fail, in tab order. */
export const getPendingVoiceChecks = (values: FormValues): VoiceReadinessCheck[] =>
  getVoiceReadiness(values).filter((check) => !check.isReady);

/** Readable list of sections, e.g. "Prompt and Engine". */
export const formatPendingSections = (checks: VoiceReadinessCheck[]) =>
  formatList(checks.map((check) => check.label));
