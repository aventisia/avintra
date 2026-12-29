import {
  VOICE_ANALYSIS_FIELD_TYPE_LABELS,
  VOICE_ANALYSIS_LIMITS,
  VOICE_ANALYSIS_RESULTS,
} from "../constants/voice-builder.constant";
import type {
  VoiceAnalysisCriterion,
  VoiceAnalysisField,
  VoiceAnalysisFieldErrors,
  VoiceAnalysisFieldType,
  VoiceAnalysisResult,
} from "../types/voice-builder.type";

const asRecords = (value: unknown): Record<string, unknown>[] =>
  Array.isArray(value)
    ? value.map((item) => (typeof item === "object" && item !== null ? item : {}))
    : [];

const asText = (value: unknown): string => (typeof value === "string" ? value : "");

const isFieldType = (value: unknown): value is VoiceAnalysisFieldType =>
  typeof value === "string" && value in VOICE_ANALYSIS_FIELD_TYPE_LABELS;

/** Reads the ticked standard results in display order. */
export const readAnalysisResults = (value: unknown): VoiceAnalysisResult[] => {
  const results = Object.keys(VOICE_ANALYSIS_RESULTS) as VoiceAnalysisResult[];
  return Array.isArray(value) ? results.filter((result) => value.includes(result)) : results;
};

/** Reads the saved success criteria. */
export const readAnalysisCriteria = (value: unknown): VoiceAnalysisCriterion[] =>
  asRecords(value).map((item, index) => ({
    id: asText(item.id) || `saved-${index}`,
    statement: asText(item.statement),
  }));

/** Reads the saved custom fields. */
export const readAnalysisFields = (value: unknown): VoiceAnalysisField[] =>
  asRecords(value).map((item, index) => ({
    id: asText(item.id) || `saved-${index}`,
    name: asText(item.name),
    type: isFieldType(item.type) ? item.type : "text",
    description: asText(item.description),
    options: Array.isArray(item.options) ? item.options.map(asText) : [],
  }));

/** The distinct, trimmed options of a list field. */
export const getAnalysisFieldOptions = (options: string[]): string[] => {
  const seen = new Set<string>();
  return options.flatMap((option) => {
    const text = option.trim();
    if (!text || seen.has(text.toLowerCase())) return [];
    seen.add(text.toLowerCase());
    return [text];
  });
};

/** Inline errors for one custom field, mirroring backend publish validation. */
export const getAnalysisFieldErrors = (
  field: VoiceAnalysisField,
  fields: VoiceAnalysisField[],
): VoiceAnalysisFieldErrors => {
  const { minOptions, maxOptions, maxNameLength } = VOICE_ANALYSIS_LIMITS;
  const name = field.name.trim().toLowerCase();
  const options = getAnalysisFieldOptions(field.options);
  const errors: VoiceAnalysisFieldErrors = {};

  if (!name) errors.name = "Name this field.";
  else if (
    fields.some((other) => other.id !== field.id && other.name.trim().toLowerCase() === name)
  )
    errors.name = "Another field already uses this name.";
  if (!field.description.trim()) errors.description = "Describe what to look for.";
  if (field.type === "list") {
    if (options.length < minOptions || options.length > maxOptions)
      errors.options = `Add ${minOptions} to ${maxOptions} different options.`;
    else if (options.some((option) => option.length > maxNameLength))
      errors.options = `Keep each option within ${maxNameLength} characters.`;
  }
  return errors;
};
