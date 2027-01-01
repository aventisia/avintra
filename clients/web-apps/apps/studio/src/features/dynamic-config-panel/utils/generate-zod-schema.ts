import { maxError, maxLenError, minError, minLenError, reqError } from "@avplatform/ui/utils";
import { ZodBoolean, ZodNumber, ZodString, ZodTypeAny, z } from "zod";

import { validateRedactionCategories } from "@/utils/voice-redaction/voice-redaction.util";
import {
  VOICE_WEBHOOK_SECRET_MIN_LENGTH,
  isVoiceWebhookHttpsUrl,
  isVoiceWebhookSecretValid,
} from "@/utils/voice-webhook/voice-webhook.util";

import { DCPFieldSchemaType } from "..";
import { CHAT_AGENT_FIELDS } from "../constants/chat-agent-fields.constant";

const VOICE_TRANSCRIPT_WEBHOOK_ENABLED_FIELD = "__TranscriptWebhookEnabled__Voice";
const VOICE_TRANSCRIPT_WEBHOOK_URL_FIELD = "__TranscriptWebhookUrl__Voice";
const VOICE_TRANSCRIPT_WEBHOOK_SECRET_FIELD = "__TranscriptWebhookSecret__Voice";

function applyFieldOptions<T extends ZodString | ZodNumber | ZodBoolean>(
  schema: T,
  {
    name,
    label = "Field",
    defaultValue,
    required,
    min,
    max,
    minLength,
    maxLength,
  }: DCPFieldSchemaType,
): T {
  let newSchema = schema;

  if (newSchema instanceof z.ZodString) {
    if (required) newSchema = newSchema.min(1, { message: reqError(label) }) as T;
    if (minLength !== undefined)
      newSchema = (newSchema as ZodString).min(minLength, {
        message: minLenError(label, minLength),
      }) as T;
    if (maxLength !== undefined)
      newSchema = (newSchema as ZodString).max(maxLength, {
        message: maxLenError(label, maxLength),
      }) as T;
  }

  if (newSchema instanceof z.ZodNumber) {
    if (required) newSchema = newSchema.min(1, { message: reqError(label) }) as T;
    if (min !== undefined)
      newSchema = (newSchema as ZodNumber).min(min, {
        message: minError(label, min),
      }) as T;
    if (max !== undefined)
      newSchema = (newSchema as ZodNumber).max(max, {
        message: maxError(label, max),
      }) as T;
  }

  if (newSchema instanceof z.ZodBoolean) {
    if (required) {
      newSchema = (newSchema as ZodBoolean).refine((val) => val === true, {
        path: [name],
        message: reqError(label),
      }) as unknown as T;
    }
  }

  // Add default value if provided (and not undefined)
  if (defaultValue !== undefined) {
    if (newSchema instanceof z.ZodString && typeof defaultValue === "string") {
      newSchema = (newSchema as ZodString).default(defaultValue) as unknown as T;
    } else if (newSchema instanceof z.ZodNumber && typeof defaultValue === "number") {
      newSchema = (newSchema as ZodNumber).default(defaultValue) as unknown as T;
    } else if (newSchema instanceof z.ZodBoolean && typeof defaultValue === "boolean") {
      newSchema = (newSchema as ZodBoolean).default(defaultValue) as unknown as T;
    }
  }

  return newSchema;
}

/** A field declared with a blank default stays unset until the user fills it in. */
const isUnsetByDefault = (field: DCPFieldSchemaType) =>
  field.defaultValue === "" && !field.required;

function getNumberSchema(field: DCPFieldSchemaType): ZodTypeAny {
  const schema = applyFieldOptions(z.number(), field);
  const isBlankAllowed = isUnsetByDefault(field);
  // IMPORTANT NOTE: a number input reports what the user typed as a string.
  return z.preprocess(
    (value) => {
      if (typeof value !== "string") return value;
      if (value.trim() === "") return isBlankAllowed ? undefined : value;
      return Number(value);
    },
    isBlankAllowed ? schema.optional() : schema,
  );
}

function getBooleanSchema(field: DCPFieldSchemaType): ZodTypeAny {
  const schema = applyFieldOptions(z.boolean(), field);
  if (!isUnsetByDefault(field)) return schema;
  return z.preprocess((value) => (value === "" ? undefined : value), schema.optional());
}

function getNodeOutputSchema(field: DCPFieldSchemaType): ZodTypeAny {
  const valueSchema = z.string();
  const enabledSchema = z.boolean().default(true);

  if (
    field.defaultValue &&
    typeof field.defaultValue === "object" &&
    "value" in field.defaultValue &&
    "enabled" in field.defaultValue
  ) {
    if (typeof field.defaultValue.value === "string") {
      valueSchema.default(field.defaultValue.value);
    } else if (typeof field.defaultValue.enabled === "boolean") {
      enabledSchema.default(field.defaultValue.enabled);
    }
  }
  return z.object({
    value: valueSchema,
    enabled: enabledSchema,
  });
}

function getModelConfigSchema(field: DCPFieldSchemaType): ZodTypeAny {
  // Start by defining the schema without default values
  const providerSchema = z.string();
  const credentialsSchema = z.string().optional();
  const modelSchema = z.string();
  const voiceSchema = z.string().optional();
  const isJsonOutputSchema = z.boolean().optional();
  const maxOutputTokenSchema = z.number();
  const reasoningEffortSchema = z.string().optional().default("medium");

  // Check if field.defaultValue is an object and contains all expected properties
  if (field.defaultValue && typeof field.defaultValue === "object") {
    // If the structure is valid, apply default values to the schema

    if ("provider" in field.defaultValue) {
      providerSchema.default(field?.defaultValue?.provider as string);
    }
    if ("model" in field.defaultValue) {
      modelSchema.default(field?.defaultValue?.model as string);
    }
    if ("is_json_output" in field.defaultValue) {
      isJsonOutputSchema.default(field?.defaultValue?.is_json_output as boolean);
    }

    if ("max_output_tokens" in field.defaultValue) {
      maxOutputTokenSchema.default(field?.defaultValue?.max_output_tokens as number);
    }
  }

  // Return the schema at the end
  return z.object({
    provider: providerSchema,
    credential_name: credentialsSchema,
    model: modelSchema,
    voice: voiceSchema,
    is_json_output: isJsonOutputSchema,
    max_output_tokens: maxOutputTokenSchema,
    reasoning_effort: reasoningEffortSchema,
  });
}

function getToolsConfigSchema(field: DCPFieldSchemaType): ZodTypeAny {
  const actionItemSchema = z.object({
    approval: z.string().default("human"),
    action: z.string().min(1, "Action name is required"),
  });

  const toolConfigSchema = z
    .object({
      tool: z.string().min(1, "Tool is required"),
      credential_name: z.string(),
      actions: z.array(actionItemSchema).min(1, "At least one action must be selected"),
      queues: z.array(z.string()).optional(),
    })
    .superRefine((value, ctx) => {
      if (
        value.tool.trim().toLowerCase() === "queues" &&
        value.queues !== undefined &&
        value.queues.length === 0
      ) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["queues"],
          message: "At least one queue must be selected",
        });
      }
    });

  let schema: ZodTypeAny = z.array(toolConfigSchema);

  if (field?.defaultValue && Array.isArray(field.defaultValue)) {
    schema = schema.default(field.defaultValue);
  } else {
    schema = schema.default([]);
  }

  return schema;
}

function getStringArraySchema(field: DCPFieldSchemaType): ZodTypeAny {
  let schema: ZodTypeAny = z.array(z.string());

  if (field?.defaultValue && Array.isArray(field.defaultValue)) {
    schema = schema.default(field.defaultValue);
  } else {
    schema = schema.default([]);
  }

  return schema;
}

function getSuggestionsSchema(field: DCPFieldSchemaType): ZodTypeAny {
  let defaultActionsSchema: ZodTypeAny = z.array(z.string());
  let enableDynamicActionsSchema: ZodTypeAny = z.boolean();
  let followUpMessagePromptSchema: ZodTypeAny = z.string();

  if (field.defaultValue && typeof field.defaultValue === "object") {
    if ("defaultActions" in field.defaultValue) {
      defaultActionsSchema = z
        .array(z.string())
        .default(field.defaultValue.defaultActions as string[]);
    }

    if ("enableDynamicActions" in field.defaultValue) {
      enableDynamicActionsSchema = z
        .boolean()
        .default(field.defaultValue.enableDynamicActions as boolean);
    }

    if ("followUpMessagePrompt" in field.defaultValue) {
      followUpMessagePromptSchema = z
        .string()
        .default(field.defaultValue.followUpMessagePrompt as string);
    }
  }

  return z.object({
    defaultActions: defaultActionsSchema,
    enableDynamicActions: enableDynamicActionsSchema,
    followUpMessagePrompt: followUpMessagePromptSchema,
  });
}
const ESCALATION_LIMITS = {
  maxRules: 10,
  maxLabelLength: 60,
  maxConditionLength: 300,
} as const;

const escalationDestinationSchema = z.object({
  type: z.enum(["phone", "sip"]),
  phone: z.object({ number: z.string() }).optional(),
  sip: z
    .object({
      targetType: z.enum(["queue", "did", "extension", "uri"]),
      targetValue: z.string(),
      sipDomain: z.string().optional(),
      dtmf: z.string().optional(),
    })
    .optional(),
});

const escalationRuleSchema = z.object({
  id: z.string().min(1),
  type: z.enum(["phone", "sip"]),
  label: z.string().max(ESCALATION_LIMITS.maxLabelLength),
  condition: z.string().min(1).max(ESCALATION_LIMITS.maxConditionLength),
  phone: z.object({ number: z.string() }).optional(),
  sip: z
    .object({
      targetType: z.enum(["queue", "did", "extension", "uri"]),
      targetValue: z.string(),
      sipDomain: z.string().optional(),
      dtmf: z.string().optional(),
    })
    .optional(),
  fallbackDestination: escalationDestinationSchema.optional(),
});

function getRedactionCategoriesSchema(field: DCPFieldSchemaType): ZodTypeAny {
  const schema = z.array(z.object({ name: z.string() })).superRefine((categories, ctx) => {
    const message = validateRedactionCategories(categories);
    if (message) ctx.addIssue({ code: z.ZodIssueCode.custom, message });
  });
  return schema.default(Array.isArray(field.defaultValue) ? field.defaultValue : []);
}

const VOICE_ANALYSIS_LIST_FIELDS = [
  "__AnalysisResults__Voice",
  "__AnalysisCriteria__Voice",
  "__AnalysisFields__Voice",
];

function getJsonEditorSchema(field: DCPFieldSchemaType): ZodTypeAny {
  if (field.name === "__Variables__Voice" || field.name === CHAT_AGENT_FIELDS.variables) {
    return z.record(z.string()).default({});
  }

  if (field.name === "__Pronunciation__Voice") {
    return z
      .array(z.object({ term: z.string().min(1), pronunciation: z.string().min(1) }))
      .default([]);
  }

  if (field.name === "__EscalationRules__Voice") {
    return z.array(escalationRuleSchema).max(ESCALATION_LIMITS.maxRules).default([]);
  }

  if (VOICE_ANALYSIS_LIST_FIELDS.includes(field.name)) {
    return z.array(z.unknown()).default([]);
  }

  return applyFieldOptions(z.string(), field);
}

function getVoiceConfigSchema(field: DCPFieldSchemaType): ZodTypeAny {
  // 1. Explicitly type variables as ZodTypeAny so they can accept the ZodDefault wrapper later
  let languageSchema: ZodTypeAny = z.string();
  let voiceSchema: ZodTypeAny = z.string();
  let speedSchema: ZodTypeAny = z.number().min(0.25).max(4.0);
  // let pitchSchema: ZodTypeAny = z.number().min(0.5).max(2.0);

  // 2. Reassign the variables with the newly generated default schemas
  if (field.defaultValue && typeof field.defaultValue === "object") {
    if ("language" in field.defaultValue) {
      languageSchema = z.string().default(field.defaultValue.language as string);
    }

    if ("voice" in field.defaultValue) {
      voiceSchema = z.string().default(field.defaultValue.voice as string);
    }

    if ("speed" in field.defaultValue) {
      speedSchema = z
        .number()
        .min(0.25)
        .max(4.0)
        .default(field.defaultValue.speed as number);
    }

    // if ("pitch" in field.defaultValue) {
    //   pitchSchema = z
    //     .number()
    //     .min(0.5)
    //     .max(2.0)
    //     .default(field.defaultValue.pitch as number);
    // }
  }

  // 3. Return the final object
  return z.object({
    language: languageSchema,
    voice: voiceSchema,
    speed: speedSchema,
    // pitch: pitchSchema,
  });
}

function getKnowledgeBaseConfigSchema(field: DCPFieldSchemaType): ZodTypeAny {
  // Start by defining the schema without default values
  const knowledgeBaseSchema = z.preprocess((val) => {
    if (Array.isArray(val)) {
      return val;
    }

    if (typeof val === "string") {
      return val
        .split(",")
        .map((item) => item.trim())
        .filter((item) => item.length > 0);
    }

    return [];
  }, z.array(z.string()));
  const retrievalTypeSchema = z.string().optional();
  const sourceThresholdSchema = z.number();
  const numberOfChunksSchema = z.number();

  // Check if field.defaultValue is an object and contains all expected properties
  if (field.defaultValue && typeof field.defaultValue === "object") {
    // If the structure is valid, apply default values to the schema

    if ("knowledgeBase" in field.defaultValue) {
      const defaultKnowledgeBase = field?.defaultValue?.knowledgeBase;
      const normalizedKnowledgeBase = Array.isArray(defaultKnowledgeBase)
        ? defaultKnowledgeBase
        : typeof defaultKnowledgeBase === "string"
          ? defaultKnowledgeBase
              .split(",")
              .map((item) => item.trim())
              .filter((item) => item.length > 0)
          : [];

      knowledgeBaseSchema.default(normalizedKnowledgeBase as string[]);
    }
    if ("retrievalType" in field.defaultValue) {
      retrievalTypeSchema.default(field?.defaultValue?.retrievalType as string);
    }
    if ("sourceThreshold" in field.defaultValue) {
      sourceThresholdSchema.default(field?.defaultValue?.sourceThreshold as number);
    }
    if ("numberOfChunks" in field.defaultValue) {
      numberOfChunksSchema.default(field?.defaultValue?.numberOfChunks as number);
    }
  }

  // Return the schema at the end
  return z.object({
    knowledgeBase: knowledgeBaseSchema,
    numberOfChunks: numberOfChunksSchema,
    retrievalType: retrievalTypeSchema,
    sourceThreshold: sourceThresholdSchema,
  });
}

function getSkillsConfigSchema(field: DCPFieldSchemaType): ZodTypeAny {
  const skillsSchema = z.preprocess((val) => {
    if (Array.isArray(val)) {
      return val;
    }

    if (typeof val === "string") {
      return val
        .split(",")
        .map((item) => item.trim())
        .filter((item) => item.length > 0);
    }

    return [];
  }, z.array(z.string()));

  if (
    field.defaultValue &&
    typeof field.defaultValue === "object" &&
    "skills" in field.defaultValue
  ) {
    const defaultSkills = field?.defaultValue?.skills;
    const normalizedSkills = Array.isArray(defaultSkills)
      ? defaultSkills
      : typeof defaultSkills === "string"
        ? defaultSkills
            .split(",")
            .map((item) => item.trim())
            .filter((item) => item.length > 0)
        : [];

    skillsSchema.default(normalizedSkills as string[]);
  }

  return z.object({
    skills: skillsSchema,
  });
}

function getMemoryConfigSchema(field: DCPFieldSchemaType): ZodTypeAny {
  // Start by defining the schema without default values
  const memoryProviderSchema = z.string();
  const maxDataStoredSchema = z.number();

  // Check if field.defaultValue is an object and contains all expected properties
  if (field.defaultValue && typeof field.defaultValue === "object") {
    // If the structure is valid, apply default values to the schema

    if ("memoryProvider" in field.defaultValue) {
      memoryProviderSchema.default(field?.defaultValue?.memoryProvider as string);
    }
    if ("maxDataStored" in field.defaultValue) {
      maxDataStoredSchema.default(field?.defaultValue?.maxDataStored as number);
    }
  }

  // Return the schema at the end
  return z.object({
    memoryProvider: memoryProviderSchema,
    maxDataStored: maxDataStoredSchema,
  });
}

function getConditionSchema(field: DCPFieldSchemaType): ZodTypeAny {
  // Recursively generate schema for array items
  if (Array.isArray(field.conditionSchema)) {
    const itemShapes: Record<string, ZodTypeAny> = {};
    field.conditionSchema.forEach((subField) => {
      itemShapes[subField.name] = getZodType(subField);
    });
    let arrSchema = z.array(z.object(itemShapes));
    if (field.required) {
      arrSchema = arrSchema.min(1, {
        message: reqError(field.label || "Field"),
      });
    }
    return arrSchema;
  }
  // fallback if schema is missing
  return z.array(z.any());
}

function getQueueConditionalGroupSchema(field: DCPFieldSchemaType): ZodTypeAny {
  if (!Array.isArray(field.conditionSchema)) {
    return z.array(z.any());
  }

  // Build object shape dynamically from conditionSchema
  const itemShapes: Record<string, ZodTypeAny> = {};

  field.conditionSchema.forEach((subField) => {
    itemShapes[subField.name] = getZodType(subField);
  });

  const conditionObject = z.object(itemShapes);

  let arrSchema = z.array(conditionObject);

  if (field.required) {
    arrSchema = arrSchema.min(1, {
      message: reqError(field.label || "Conditions"),
    });
  }

  return arrSchema;
}

function getNameValueListSchema(): ZodTypeAny {
  // IMPORTANT NOTE: an untouched new step holds the generated blank default, not a list.
  return z.preprocess(
    (value) => (value === "" ? [] : value),
    z.array(z.object({ name: z.string(), value: z.unknown() })),
  );
}

function getZodType(field: DCPFieldSchemaType): ZodTypeAny {
  switch (field.type) {
    case "number":
      return getNumberSchema(field);
    case "checkbox":
    case "switch":
    case "cloud-execution-switch":
      return getBooleanSchema(field);
    case "condition-groups":
      return getConditionSchema(field);
    case "config-panel-output":
      return getNodeOutputSchema(field);
    case "model-config-select":
      return getModelConfigSchema(field);
    case "voice-config-select":
      return getVoiceConfigSchema(field);
    case "knowledge-base-config":
      return getKnowledgeBaseConfigSchema(field);
    case "skills-config":
      return getSkillsConfigSchema(field);
    case "memory-config":
      return getMemoryConfigSchema(field);
    case "queue-conditional-group":
    case "queue-priority-group":
      return getQueueConditionalGroupSchema(field);
    case "tools-config-select":
      return getToolsConfigSchema(field);
    case "json-editor":
      return getJsonEditorSchema(field);
    case "string-array":
    case "tag-input":
      return getStringArraySchema(field);
    case "multi-selector":
      return getStringArraySchema(field);
    case "suggestions":
      return getSuggestionsSchema(field);
    case "name-value-list":
      return getNameValueListSchema();
    case "voice-redaction-categories":
      return getRedactionCategoriesSchema(field);
    default:
      return applyFieldOptions(z.string(), field); // Fallback to string
  }
}

export function generateZodSchema(
  config: DCPFieldSchemaType[],
): z.ZodObject<Record<string, ZodTypeAny>> {
  const shape: Record<string, ZodTypeAny> = {};
  config.forEach((field) => {
    if (field.name === VOICE_TRANSCRIPT_WEBHOOK_SECRET_FIELD) {
      // IMPORTANT NOTE: the secret field must reach validateVoiceTranscriptWebhook even when a
      // legacy graph holds a credential-reference object, so the re-entry message is shown.
      shape[field.name] = z
        .unknown()
        .default(typeof field.defaultValue === "string" ? field.defaultValue : "");
      return;
    }

    shape[field.name] = getZodType(field);
  });
  return z.object(shape);
}

const VOICE_ENGINE_MODE_FIELD = "__EngineMode__Voice";
const REALTIME_VOICE_MODEL_FIELD = "__ModelConfig__RealtimeVoice";
const PIPELINE_LLM_FIELD = "__ModelConfig__Voice";
const PIPELINE_STT_FIELD = "__ModelConfig__SpeechToText";
const PIPELINE_TTS_FIELD = "__ModelConfig__TextToSpeech";

const PIPELINE_COMPONENTS: { field: string; label: string }[] = [
  { field: PIPELINE_STT_FIELD, label: "speech-to-text" },
  { field: PIPELINE_LLM_FIELD, label: "language model" },
  { field: PIPELINE_TTS_FIELD, label: "text-to-speech" },
];

const hasProviderAndModel = (value: unknown): boolean => {
  if (!value || typeof value !== "object") return false;
  const { provider, model } = value as { provider?: unknown; model?: unknown };
  return (
    typeof provider === "string" &&
    provider.trim() !== "" &&
    typeof model === "string" &&
    model.trim() !== ""
  );
};

function validateVoiceAgentEngine(data: Record<string, unknown>, ctx: z.RefinementCtx): void {
  const mode = data[VOICE_ENGINE_MODE_FIELD];

  if (mode === "realtime") {
    if (!hasProviderAndModel(data[REALTIME_VOICE_MODEL_FIELD])) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: [REALTIME_VOICE_MODEL_FIELD, "provider"],
        message: "Select a realtime provider and model, or switch Engine Mode to Pipeline.",
      });
    }
    return;
  }

  if (mode === "pipeline") {
    PIPELINE_COMPONENTS.forEach(({ field, label }) => {
      if (!hasProviderAndModel(data[field])) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: [field, "provider"],
          message: `Select a ${label} provider and model, or switch Engine Mode to Realtime.`,
        });
      }
    });
  }
}

function validateVoiceTranscriptWebhook(data: Record<string, unknown>, ctx: z.RefinementCtx): void {
  if (data[VOICE_TRANSCRIPT_WEBHOOK_ENABLED_FIELD] === true) {
    const url = data[VOICE_TRANSCRIPT_WEBHOOK_URL_FIELD];
    const trimmedUrl = typeof url === "string" ? url.trim() : "";

    if (trimmedUrl === "") {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: [VOICE_TRANSCRIPT_WEBHOOK_URL_FIELD],
        message: "Endpoint URL is required when the webhook is enabled.",
      });
    } else if (!isVoiceWebhookHttpsUrl(trimmedUrl)) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: [VOICE_TRANSCRIPT_WEBHOOK_URL_FIELD],
        message: "Enter a valid HTTPS URL, for example https://example.com/voice-transcript.",
      });
    }
  }

  const secret = data[VOICE_TRANSCRIPT_WEBHOOK_SECRET_FIELD];
  if (!isVoiceWebhookSecretValid(secret)) {
    const isLegacyReference =
      secret !== undefined && secret !== null && secret !== "" && typeof secret !== "string";
    ctx.addIssue({
      code: z.ZodIssueCode.custom,
      path: [VOICE_TRANSCRIPT_WEBHOOK_SECRET_FIELD],
      message: isLegacyReference
        ? "Signing secret must be re-entered as plain text of at least 16 characters."
        : `Signing secret must be at least ${VOICE_WEBHOOK_SECRET_MIN_LENGTH} characters.`,
    });
  }
}

/**
 * Wraps a node config schema with VoiceAgent engine-mode validation when the
 * config declares an Engine Mode field; every other config is returned unchanged.
 */
export function withVoiceAgentEngineRefinement(
  schema: z.ZodObject<Record<string, ZodTypeAny>>,
  config: DCPFieldSchemaType[],
): ZodTypeAny {
  if (!config.some((field) => field.name === VOICE_ENGINE_MODE_FIELD)) return schema;

  return schema.superRefine((data, ctx) => {
    validateVoiceAgentEngine(data as Record<string, unknown>, ctx);
    validateVoiceTranscriptWebhook(data as Record<string, unknown>, ctx);
  });
}
