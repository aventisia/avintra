import { describe, expect, it } from "vitest";

import { VOICE_WEBHOOK_SECRET_REFERENCE_MESSAGE } from "@/utils/voice-webhook/voice-webhook.util";

import { VOICE_FIELDS } from "../../constants/voice-builder.constant";
import type { VoiceEscalationRule, VoiceReadinessCheck } from "../../types/voice-builder.type";
import {
  createEscalationRule,
  formatPendingSections,
  getEscalationRuleErrors,
  getInactiveEngineModelFields,
  getInstructionVariables,
  getLastFallbackEmailErrors,
  getPendingVoiceChecks,
  getPersonaVariables,
  getPromptStageMarks,
  getTemplateVariables,
  getUndefinedVariables,
  getUnfilledVariables,
  getUsedVariables,
  getVoiceReadiness,
  hasUnreadableEscalationRules,
  isE164Number,
  isRealtimeReady,
  isValidDtmf,
  isValidEscalationEmail,
  isVoiceWebhookConfigured,
  readEscalationRules,
  resetInactiveEngineModels,
  resolveSipCallTo,
  syncEscalationRules,
  toStoredEscalationRule,
  toVariableName,
} from "../voice-builder.util";

const READY_PIPELINE = {
  [VOICE_FIELDS.goal]: "Book calls",
  [VOICE_FIELDS.speechToText]: { model: "nova-3" },
  [VOICE_FIELDS.languageModel]: { provider: "openai", model: "gpt-4o" },
  [VOICE_FIELDS.textToSpeech]: { model: "sonic-2" },
  [VOICE_FIELDS.pipelineVoiceConfig]: { voice: "alloy" },
};

const READY_REALTIME_MODEL = {
  provider: "openai",
  model: "gpt-realtime",
  credential_name: "openai-key",
};

const READY_REALTIME = {
  [VOICE_FIELDS.goal]: "Book calls",
  [VOICE_FIELDS.engineMode]: "realtime",
  [VOICE_FIELDS.realtimeModel]: READY_REALTIME_MODEL,
  [VOICE_FIELDS.realtimeVoiceConfig]: { voice: "marin" },
};

describe("getPromptStageMarks", () => {
  it("marks persona and instructions to do while neither goal nor instructions is set", () => {
    expect(getPromptStageMarks({})).toEqual({
      persona: "todo",
      instructions: "todo",
      opening: "ready",
      variables: "idle",
    });
    expect(getPromptStageMarks({ [VOICE_FIELDS.role]: "Receptionist" })).toMatchObject({
      persona: "todo",
      instructions: "todo",
    });
  });

  it("marks a filled stage ready and an empty optional one idle once the tab rule passes", () => {
    expect(getPromptStageMarks({ [VOICE_FIELDS.goal]: "Book calls" })).toMatchObject({
      persona: "ready",
      instructions: "idle",
    });
    expect(getPromptStageMarks({ [VOICE_FIELDS.instructions]: "Be brief" })).toMatchObject({
      persona: "idle",
      instructions: "ready",
    });
  });

  it("marks opening to do only when the agent speaks first with no introduction", () => {
    expect(getPromptStageMarks({ [VOICE_FIELDS.firstSpeaker]: "ai" }).opening).toBe("todo");
    expect(
      getPromptStageMarks({ [VOICE_FIELDS.firstSpeaker]: "ai", [VOICE_FIELDS.introduction]: "Hi" })
        .opening,
    ).toBe("ready");
    expect(
      getPromptStageMarks({ [VOICE_FIELDS.firstSpeaker]: "human", [VOICE_FIELDS.introduction]: "" })
        .opening,
    ).toBe("ready");
  });

  it("marks variables to do until each placeholder has a value, and ready after", () => {
    expect(getPromptStageMarks({ [VOICE_FIELDS.goal]: "Help {{name}}" }).variables).toBe("todo");
    expect(
      getPromptStageMarks({
        [VOICE_FIELDS.goal]: "Help {{name}}",
        [VOICE_FIELDS.variables]: { name: " " },
      }).variables,
    ).toBe("todo");
    expect(
      getPromptStageMarks({
        [VOICE_FIELDS.goal]: "Help {{name}}",
        [VOICE_FIELDS.variables]: { name: "Ada" },
      }).variables,
    ).toBe("ready");
    expect(getPromptStageMarks({ [VOICE_FIELDS.variables]: {} }).variables).toBe("idle");
  });
});

describe("getUsedVariables and getUndefinedVariables", () => {
  const values = {
    [VOICE_FIELDS.goal]: "Help {{ name }} at {{company}}",
    [VOICE_FIELDS.introduction]: "Hi {{name}}",
    [VOICE_FIELDS.variables]: { company: "Acme", unused: "x" },
  };

  it("lists each placeholder once across the prompt fields", () => {
    expect(getUsedVariables(values)).toEqual(["name", "company"]);
  });

  it("lists only the placeholders no variable defines", () => {
    expect(getUndefinedVariables(values)).toEqual(["name"]);
  });

  it("lists the placeholders that are undefined or have a blank value", () => {
    expect(
      getUnfilledVariables({ ...values, [VOICE_FIELDS.variables]: { company: " ", unused: "x" } }),
    ).toEqual(["name", "company"]);
  });
});

describe("getTemplateVariables", () => {
  it("lists every placeholder a template uses once", () => {
    expect(
      getTemplateVariables({
        id: "t",
        name: "T",
        description: "",
        role: "Agent for {{business_name}}",
        goal: "Help",
        instructions: "Mention {{ city }}",
        introduction: "Hi, {{business_name}} here",
      }),
    ).toEqual(["business_name", "city"]);
  });
});

describe("getPersonaVariables and getInstructionVariables", () => {
  const values = {
    [VOICE_FIELDS.role]: "Greeter for {{business_name}}",
    [VOICE_FIELDS.goal]: "Book for {{my_name}}",
    [VOICE_FIELDS.instructions]: "Say hi to {{my_name}}",
    [VOICE_FIELDS.introduction]: "Hi {{guest}}",
  };

  it("lists only the placeholders the persona fields use", () => {
    expect(getPersonaVariables(values)).toEqual(["my_name", "business_name"]);
  });

  it("lists only the placeholders the instructions use", () => {
    expect(getInstructionVariables(values)).toEqual(["my_name"]);
  });
});

describe("toVariableName", () => {
  it("keeps the characters the runtime resolves and joins words with underscores", () => {
    expect(toVariableName("{{business name}}")).toBe("business_name");
    expect(toVariableName("caller-id")).toBe("caller_id");
    expect(toVariableName("order.total$")).toBe("order.total");
  });
});

describe("getInactiveEngineModelFields", () => {
  it("targets the engine that is not selected", () => {
    expect(getInactiveEngineModelFields("realtime")).toEqual([
      VOICE_FIELDS.speechToText,
      VOICE_FIELDS.languageModel,
      VOICE_FIELDS.textToSpeech,
    ]);
    expect(getInactiveEngineModelFields("pipeline")).toEqual([VOICE_FIELDS.realtimeModel]);
  });
});

describe("voice webhook helpers", () => {
  it("reports a configured webhook from its switch and HTTPS URL", () => {
    expect(
      isVoiceWebhookConfigured({
        [VOICE_FIELDS.transcriptWebhookEnabled]: true,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
      }),
    ).toBe(true);
    expect(
      isVoiceWebhookConfigured({
        [VOICE_FIELDS.transcriptWebhookEnabled]: true,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
        [VOICE_FIELDS.transcriptWebhookSecret]: "super-secret-signing-key",
      }),
    ).toBe(true);
    expect(
      isVoiceWebhookConfigured({
        [VOICE_FIELDS.transcriptWebhookEnabled]: true,
        [VOICE_FIELDS.transcriptWebhookUrl]: "http://example.com/hook",
      }),
    ).toBe(false);
    expect(
      isVoiceWebhookConfigured({
        [VOICE_FIELDS.transcriptWebhookEnabled]: true,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://user:pass@example.com/hook",
      }),
    ).toBe(false);
    expect(
      isVoiceWebhookConfigured({
        [VOICE_FIELDS.transcriptWebhookEnabled]: true,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
        [VOICE_FIELDS.transcriptWebhookSecret]: "short-secret",
      }),
    ).toBe(false);
    expect(
      isVoiceWebhookConfigured({
        [VOICE_FIELDS.transcriptWebhookEnabled]: true,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
        [VOICE_FIELDS.transcriptWebhookSecret]: { credential_name: "Billing signer" },
      }),
    ).toBe(false);
    expect(
      isVoiceWebhookConfigured({
        [VOICE_FIELDS.transcriptWebhookEnabled]: false,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
      }),
    ).toBe(false);
  });
});

describe("resetInactiveEngineModels", () => {
  const makeForm = (store: Record<string, unknown>) => {
    const setCalls: string[] = [];
    return {
      setCalls,
      store,
      form: {
        getValues: (name: string) => store[name],
        setValue: (name: string, value: unknown) => {
          setCalls.push(name);
          const dot = name.indexOf(".");
          const field = name.slice(0, dot);
          const key = name.slice(dot + 1);
          store[field] = { ...((store[field] as Record<string, unknown>) ?? {}), [key]: value };
        },
      },
    };
  };

  it("clears the pipeline models and keeps voices when realtime is selected", () => {
    const { form, store, setCalls } = makeForm({
      [VOICE_FIELDS.engineMode]: "realtime",
      [VOICE_FIELDS.speechToText]: { provider: "deepgram", model: "nova-3" },
      [VOICE_FIELDS.languageModel]: { provider: "openai", model: "gpt-4o" },
      [VOICE_FIELDS.textToSpeech]: { provider: "cartesia", model: "sonic-2", credential_name: "k" },
      [VOICE_FIELDS.pipelineVoiceConfig]: { voice: "alloy" },
      [VOICE_FIELDS.realtimeModel]: { provider: "openai", model: "gpt-realtime" },
    });
    expect(resetInactiveEngineModels(form)).toBe(true);
    expect(store[VOICE_FIELDS.speechToText]).toMatchObject({ provider: "", model: "" });
    expect(store[VOICE_FIELDS.pipelineVoiceConfig]).toMatchObject({ voice: "alloy" });
    expect(store[VOICE_FIELDS.realtimeModel]).toMatchObject({ model: "gpt-realtime" });
    expect(setCalls.length).toBeGreaterThan(0);
  });

  it("clears the realtime model when pipeline is selected", () => {
    const { form, store } = makeForm({
      [VOICE_FIELDS.engineMode]: "pipeline",
      [VOICE_FIELDS.realtimeModel]: { provider: "openai", model: "gpt-realtime" },
    });
    expect(resetInactiveEngineModels(form)).toBe(true);
    expect(store[VOICE_FIELDS.realtimeModel]).toMatchObject({ provider: "", model: "" });
  });

  it("leaves an already empty engine untouched", () => {
    const { form, setCalls } = makeForm({ [VOICE_FIELDS.engineMode]: "pipeline" });
    expect(resetInactiveEngineModels(form)).toBe(false);
    expect(setCalls).toEqual([]);
  });

  it("does nothing when the engine mode is unknown", () => {
    const { form, setCalls } = makeForm({
      [VOICE_FIELDS.realtimeModel]: { provider: "openai", model: "gpt-realtime" },
    });
    expect(resetInactiveEngineModels(form)).toBe(false);
    expect(setCalls).toEqual([]);
  });
});

describe("getVoiceReadiness", () => {
  it("passes the prompt and engine checks once every pipeline step is set", () => {
    expect(getVoiceReadiness(READY_PIPELINE)).toEqual([
      { section: "prompt", label: "Prompt", hint: "", isReady: true },
      { section: "engine", label: "Engine", hint: "", isReady: true },
      { section: "privacy", label: "Privacy", hint: "", isReady: true },
      { section: "analysis", label: "Analysis", hint: "", isReady: true },
    ]);
  });

  it("blocks publishing when redaction is on with categories but no model", () => {
    const redacting = {
      ...READY_PIPELINE,
      [VOICE_FIELDS.redactionTranscriptEnabled]: true,
      [VOICE_FIELDS.redactionCategories]: [{ name: "email" }],
    };

    expect(getVoiceReadiness(redacting)[2]).toMatchObject({
      section: "privacy",
      isReady: false,
      hint: "Pick an AI redaction model.",
    });
    expect(
      getVoiceReadiness({
        ...redacting,
        [VOICE_FIELDS.redactionModel]: { provider: "openai", model: "gpt-4o-mini" },
      })[2].isReady,
    ).toBe(true);
  });

  it("blocks recording-only redaction without a model", () => {
    const recording = {
      ...READY_PIPELINE,
      [VOICE_FIELDS.redactionTranscriptEnabled]: false,
      [VOICE_FIELDS.redactionRecordingEnabled]: true,
      [VOICE_FIELDS.redactionCategories]: [{ name: "email" }],
    };

    expect(getVoiceReadiness(recording)[2]).toMatchObject({
      section: "privacy",
      isReady: false,
      hint: "Pick an AI redaction model.",
    });
  });

  it("treats a whitespace-only provider or model as missing", () => {
    const redacting = {
      ...READY_PIPELINE,
      [VOICE_FIELDS.redactionTranscriptEnabled]: true,
      [VOICE_FIELDS.redactionCategories]: [{ name: "email" }],
      [VOICE_FIELDS.redactionModel]: { provider: "  ", model: "gpt-4o-mini" },
    };

    expect(getVoiceReadiness(redacting)[2].isReady).toBe(false);
  });

  it("requires an HTTPS URL and enforces the optional signing-secret minimum when the webhook is on", () => {
    const enabled = {
      ...READY_PIPELINE,
      [VOICE_FIELDS.transcriptWebhookEnabled]: true,
    };

    expect(getVoiceReadiness(enabled)[2]).toMatchObject({
      isReady: false,
      hint: "Add a transcript webhook URL.",
    });
    expect(
      getVoiceReadiness({
        ...enabled,
        [VOICE_FIELDS.transcriptWebhookUrl]: "http://example.com",
      })[2],
    ).toMatchObject({ isReady: false, hint: "Enter a valid HTTPS webhook URL." });
    expect(
      getVoiceReadiness({
        ...enabled,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://user:pass@example.com/hook",
      })[2],
    ).toMatchObject({ isReady: false, hint: "Enter a valid HTTPS webhook URL." });
    expect(
      getVoiceReadiness({
        ...enabled,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
        [VOICE_FIELDS.transcriptWebhookSecret]: "",
      })[2],
    ).toEqual({ section: "privacy", label: "Privacy", hint: "", isReady: true });
    expect(
      getVoiceReadiness({
        ...enabled,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
        [VOICE_FIELDS.transcriptWebhookSecret]: "   ",
      })[2],
    ).toMatchObject({
      isReady: false,
      hint: "Signing secret must be at least 16 characters.",
    });
    expect(
      getVoiceReadiness({
        ...READY_PIPELINE,
        [VOICE_FIELDS.transcriptWebhookEnabled]: false,
        [VOICE_FIELDS.transcriptWebhookSecret]: "short-secret",
      })[2],
    ).toMatchObject({
      isReady: false,
      hint: "Signing secret must be at least 16 characters.",
    });
    expect(
      getVoiceReadiness({
        ...enabled,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
        [VOICE_FIELDS.transcriptWebhookSecret]: "short-secret",
      })[2],
    ).toMatchObject({
      isReady: false,
      hint: "Signing secret must be at least 16 characters.",
    });
    expect(
      getVoiceReadiness({
        ...enabled,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
        [VOICE_FIELDS.transcriptWebhookSecret]: "super-secret-signing-key",
      })[2],
    ).toEqual({ section: "privacy", label: "Privacy", hint: "", isReady: true });
    expect(
      getVoiceReadiness({
        ...enabled,
        [VOICE_FIELDS.transcriptWebhookUrl]: "https://example.com/hook",
        [VOICE_FIELDS.transcriptWebhookSecret]: { credential_name: "Billing signer" },
      })[2],
    ).toMatchObject({
      isReady: false,
      hint: VOICE_WEBHOOK_SECRET_REFERENCE_MESSAGE,
    });
  });

  it("asks for the language model before the speech models", () => {
    expect(
      getVoiceReadiness({
        ...READY_PIPELINE,
        [VOICE_FIELDS.languageModel]: { provider: "openai" },
      })[1],
    ).toMatchObject({ isReady: false, hint: "Pick a language model." });
    expect(
      getVoiceReadiness({ ...READY_PIPELINE, [VOICE_FIELDS.pipelineVoiceConfig]: {} })[1],
    ).toMatchObject({
      isReady: false,
      hint: "Pick speech-to-text and text-to-speech models, and a voice.",
    });
  });

  it("judges a realtime agent by its realtime model and voice", () => {
    expect(getVoiceReadiness(READY_REALTIME)[1]).toMatchObject({
      section: "engine",
      isReady: true,
    });
    expect(
      getVoiceReadiness({
        ...READY_REALTIME,
        [VOICE_FIELDS.realtimeVoiceConfig]: { voice: "" },
      })[1],
    ).toMatchObject({
      isReady: false,
      hint: "Pick a realtime provider, a model, the credential it uses, and a voice.",
    });
  });

  it("keeps the engine voice checks independent", () => {
    expect(
      getVoiceReadiness({ ...READY_PIPELINE, [VOICE_FIELDS.realtimeVoiceConfig]: {} })[1].isReady,
    ).toBe(true);
    expect(
      getVoiceReadiness({ ...READY_REALTIME, [VOICE_FIELDS.pipelineVoiceConfig]: {} })[1].isReady,
    ).toBe(true);
  });

  it("blocks the prompt until every placeholder has a value", () => {
    const values = {
      ...READY_PIPELINE,
      [VOICE_FIELDS.role]: "Front desk for {{business_name}}",
      [VOICE_FIELDS.introduction]: "Welcome to {{city}}",
      [VOICE_FIELDS.variables]: { business_name: "" },
    };
    expect(getVoiceReadiness(values)[0]).toMatchObject({
      isReady: false,
      hint: "Give {{business_name}} and {{city}} a value under Dynamic variables.",
    });
    expect(
      getVoiceReadiness({
        ...values,
        [VOICE_FIELDS.variables]: { business_name: "Acme", city: "Pune" },
      })[0].isReady,
    ).toBe(true);
  });

  it("requires an introduction when the agent speaks first", () => {
    expect(
      getVoiceReadiness({ ...READY_PIPELINE, [VOICE_FIELDS.firstSpeaker]: "ai" })[0],
    ).toMatchObject({ isReady: false, hint: "Write what the agent says first." });
  });
});

describe("isRealtimeReady", () => {
  it("requires a provider, a model, a credential name, and a voice", () => {
    expect(isRealtimeReady(READY_REALTIME)).toBe(true);
    expect(
      isRealtimeReady({
        ...READY_REALTIME,
        [VOICE_FIELDS.realtimeModel]: { ...READY_REALTIME_MODEL, credential_name: " " },
      }),
    ).toBe(false);
    expect(
      isRealtimeReady({
        ...READY_REALTIME,
        [VOICE_FIELDS.realtimeModel]: { ...READY_REALTIME_MODEL, model: "" },
      }),
    ).toBe(false);
    expect(
      isRealtimeReady({
        ...READY_REALTIME,
        [VOICE_FIELDS.realtimeVoiceConfig]: { voice: " " },
      }),
    ).toBe(false);
    expect(isRealtimeReady({})).toBe(false);
  });
});

describe("getPendingVoiceChecks", () => {
  it("returns only the failing checks, in tab order", () => {
    expect(getPendingVoiceChecks({}).map((check) => check.section)).toEqual(["prompt", "engine"]);
    expect(
      getPendingVoiceChecks({ ...READY_PIPELINE, [VOICE_FIELDS.goal]: "" }).map(
        (check) => check.section,
      ),
    ).toEqual(["prompt"]);
    expect(getPendingVoiceChecks(READY_PIPELINE)).toEqual([]);
  });
});

describe("formatPendingSections", () => {
  const pending = (label: string): VoiceReadinessCheck => ({
    section: "prompt",
    label,
    hint: "",
    isReady: false,
  });

  it("joins section labels into a readable list", () => {
    expect(formatPendingSections([])).toBe("");
    expect(formatPendingSections([pending("Prompt")])).toBe("Prompt");
    expect(formatPendingSections([pending("Prompt"), pending("Engine")])).toBe("Prompt and Engine");
    expect(formatPendingSections([pending("Prompt"), pending("Engine"), pending("Tools")])).toBe(
      "Prompt, Engine and Tools",
    );
  });
});

const phoneRule = (patch: Partial<VoiceEscalationRule> = {}): VoiceEscalationRule => ({
  id: "rule-1",
  type: "phone",
  label: "Billing",
  condition: "Caller asks about invoices",
  phone: { number: "+60123456789" },
  ...patch,
});

const SIP_DESTINATION = {
  targetType: "queue",
  targetValue: "7001",
  sipDomain: "acme.sip.twilio.com",
  dtmf: "wwww7001#",
} as const;

const sipRule = (patch: Partial<VoiceEscalationRule> = {}): VoiceEscalationRule => ({
  id: "rule-2",
  type: "sip",
  label: "Support",
  condition: "Caller needs technical help",
  sip: { ...SIP_DESTINATION },
  ...patch,
});

const createEscalationForm = (values: Record<string, unknown>) => {
  const store = { ...values };
  return {
    values: store,
    getValues: (name?: string) => (name === undefined ? store : store[name]),
    setValue: (name: string, value: unknown) => {
      store[name] = value;
    },
  };
};

describe("readEscalationRules", () => {
  it("reads stored rules and normalizes their destinations", () => {
    expect(
      readEscalationRules({
        [VOICE_FIELDS.escalationRules]: [
          {
            id: "rule-1",
            type: "PHONE",
            label: " Billing ",
            condition: " Invoices ",
            phone: { number: " +60123456789 " },
          },
          {
            id: "rule-2",
            type: "sip",
            label: "Support",
            condition: "Help",
            sip: { targetValue: "7001" },
          },
        ],
      }),
    ).toEqual([
      {
        id: "rule-1",
        type: "phone",
        label: "Billing",
        condition: "Invoices",
        phone: { number: "+60123456789" },
      },
      {
        id: "rule-2",
        type: "sip",
        label: "Support",
        condition: "Help",
        sip: { targetType: "queue", targetValue: "7001", sipDomain: "", dtmf: "" },
      },
    ]);
  });

  it("parses a rules value stored as a JSON string", () => {
    expect(
      readEscalationRules({
        [VOICE_FIELDS.escalationRules]: JSON.stringify([toStoredEscalationRule(phoneRule())]),
      }),
    ).toEqual([phoneRule()]);
  });

  it("synthesizes one phone rule from the legacy keys", () => {
    expect(
      readEscalationRules({
        [VOICE_FIELDS.escalationEnabled]: true,
        [VOICE_FIELDS.escalationDestination]: "+60123456789",
        [VOICE_FIELDS.escalationCondition]: "Caller asks for billing",
      }),
    ).toEqual([
      {
        id: "legacy",
        type: "phone",
        label: "Escalation",
        condition: "Caller asks for billing",
        phone: { number: "+60123456789" },
      },
    ]);
  });

  it("returns no rules when escalation is off and nothing is stored", () => {
    expect(
      readEscalationRules({
        [VOICE_FIELDS.escalationEnabled]: false,
        [VOICE_FIELDS.escalationDestination]: "+60123456789",
      }),
    ).toEqual([]);
  });

  it("keeps a corrupt stored array instead of replacing it with the legacy keys", () => {
    const values = {
      [VOICE_FIELDS.escalationEnabled]: true,
      [VOICE_FIELDS.escalationRules]: "[{not json",
      [VOICE_FIELDS.escalationDestination]: "+60123456789",
    };

    expect(readEscalationRules(values)).toEqual([]);
    expect(hasUnreadableEscalationRules(values[VOICE_FIELDS.escalationRules])).toBe(true);
  });
});

describe("syncEscalationRules", () => {
  it("stores the rules array and mirrors rule 0 into the legacy keys", () => {
    const form = createEscalationForm({
      [VOICE_FIELDS.escalationEnabled]: true,
      [VOICE_FIELDS.escalationRules]: JSON.stringify([toStoredEscalationRule(phoneRule())]),
      [VOICE_FIELDS.escalationDestination]: "",
      [VOICE_FIELDS.escalationCondition]: "",
    });

    syncEscalationRules(form);

    expect(form.values[VOICE_FIELDS.escalationRules]).toEqual([
      toStoredEscalationRule(phoneRule()),
    ]);
    expect(form.values[VOICE_FIELDS.escalationDestination]).toBe("+60123456789");
    expect(form.values[VOICE_FIELDS.escalationCondition]).toBe("Caller asks about invoices");
  });

  it("clears the legacy phone destination when rule 0 becomes SIP", () => {
    const form = createEscalationForm({
      [VOICE_FIELDS.escalationEnabled]: true,
      [VOICE_FIELDS.escalationRules]: [toStoredEscalationRule(sipRule())],
      [VOICE_FIELDS.escalationDestination]: "+60123456789",
      [VOICE_FIELDS.escalationCondition]: "Old condition",
    });

    syncEscalationRules(form);

    expect(form.values[VOICE_FIELDS.escalationDestination]).toBe("");
    expect(form.values[VOICE_FIELDS.escalationCondition]).toBe("Caller needs technical help");
  });

  it("leaves a corrupt rules value untouched", () => {
    const corrupt = "[{not json";
    const form = createEscalationForm({
      [VOICE_FIELDS.escalationEnabled]: true,
      [VOICE_FIELDS.escalationRules]: corrupt,
      [VOICE_FIELDS.escalationDestination]: "+60123456789",
      [VOICE_FIELDS.escalationCondition]: "Old condition",
    });

    syncEscalationRules(form);

    expect(form.values[VOICE_FIELDS.escalationRules]).toBe(corrupt);
    expect(form.values[VOICE_FIELDS.escalationDestination]).toBe("+60123456789");
  });
});

describe("resolveSipCallTo", () => {
  it("composes queue, DID, and extension targets with the rule domain", () => {
    const domain = "acme.sip.twilio.com";
    expect(resolveSipCallTo({ ...SIP_DESTINATION })).toBe(`sip:7001@${domain}`);
    expect(
      resolveSipCallTo({
        ...SIP_DESTINATION,
        targetType: "did",
        targetValue: "+60123456789",
      }),
    ).toBe(`sip:60123456789@${domain}`);
    expect(
      resolveSipCallTo({ ...SIP_DESTINATION, targetType: "extension", targetValue: "101" }),
    ).toBe(`sip:101@${domain}`);
  });

  it("keeps a full SIP URI as typed and drops incomplete targets", () => {
    expect(
      resolveSipCallTo({
        targetType: "uri",
        targetValue: "sip:sales@acme.example.com",
        sipDomain: "",
        dtmf: "",
      }),
    ).toBe("sip:sales@acme.example.com");
    expect(
      resolveSipCallTo({
        targetType: "uri",
        targetValue: "sales@acme.example.com",
        sipDomain: "",
        dtmf: "",
      }),
    ).toBe("");
    expect(resolveSipCallTo({ ...SIP_DESTINATION, targetValue: "" })).toBe("");
  });

  it("drops a rule whose SIP domain is blank because the tenant domain applies at call time", () => {
    expect(resolveSipCallTo({ ...SIP_DESTINATION, sipDomain: "" })).toBe("");
  });

  it("drops a target whose value does not match its type", () => {
    expect(resolveSipCallTo({ ...SIP_DESTINATION, targetValue: "not a queue!" })).toBe("");
    expect(resolveSipCallTo({ ...SIP_DESTINATION, targetType: "did", targetValue: "12" })).toBe("");
  });
});

describe("escalation validation", () => {
  it("accepts a complete phone rule and a complete SIP rule", () => {
    expect(getEscalationRuleErrors(phoneRule())).toEqual({});
    expect(getEscalationRuleErrors(sipRule())).toEqual({});
  });

  it("rejects phone numbers that are not E.164", () => {
    expect(isE164Number("+60123456789")).toBe(true);
    expect(isE164Number("0123456789")).toBe(false);
    expect(getEscalationRuleErrors(phoneRule({ phone: { number: "0123" } }))).toMatchObject({
      number: expect.stringContaining("E.164"),
    });
  });

  it("rejects invalid SIP domains and DTMF values but accepts a blank domain", () => {
    expect(
      getEscalationRuleErrors(sipRule({ sip: { ...SIP_DESTINATION, sipDomain: "" } })),
    ).toEqual({});
    expect(
      getEscalationRuleErrors(sipRule({ sip: { ...SIP_DESTINATION, sipDomain: "not a domain" } })),
    ).toMatchObject({ sipDomain: expect.stringContaining("valid domain") });
    expect(
      getEscalationRuleErrors(
        sipRule({ sip: { ...SIP_DESTINATION, targetType: "uri", targetValue: "not-a-uri" } }),
      ),
    ).toMatchObject({ sipTargetValue: expect.stringContaining("sip:") });
    expect(isValidDtmf("wwww7001#")).toBe(true);
    expect(
      getEscalationRuleErrors(sipRule({ sip: { ...SIP_DESTINATION, dtmf: "12a" } })),
    ).toMatchObject({ dtmf: expect.stringContaining("digits") });
  });

  it("rejects invalid fallbacks, long labels, and line breaks in the condition", () => {
    expect(
      getEscalationRuleErrors(
        phoneRule({ fallbackDestination: { type: "phone", phone: { number: "123" } } }),
      ),
    ).toMatchObject({ fallback: expect.stringContaining("E.164") });
    expect(getEscalationRuleErrors(phoneRule({ label: "x".repeat(61) }))).toMatchObject({
      label: expect.stringContaining("60"),
    });
    expect(getEscalationRuleErrors(phoneRule({ condition: "line\nbreak" }))).toMatchObject({
      condition: expect.stringContaining("line breaks"),
    });
    expect(getEscalationRuleErrors(phoneRule({ condition: "line\u0080break" }))).toMatchObject({
      condition: expect.stringContaining("control characters"),
    });
  });

  it("validates the Last Fallback support team email address", () => {
    expect(isValidEscalationEmail("support@company.com")).toBe(true);
    expect(isValidEscalationEmail("  support@company.com  ")).toBe(true);
    expect(isValidEscalationEmail("support@company")).toBe(false);
    expect(isValidEscalationEmail("support@company.com;other@company.com")).toBe(false);
    expect(isValidEscalationEmail("support@company.com\n")).toBe(true);
    expect(isValidEscalationEmail("line\nbreak@company.com")).toBe(false);
    expect(isValidEscalationEmail("support@company.com\u007f")).toBe(false);
    expect(isValidEscalationEmail("support@company.com\u0080")).toBe(false);
    expect(isValidEscalationEmail("support@company.com\u009f")).toBe(false);
    expect(isValidEscalationEmail(`${"a".repeat(243)}@company.com`)).toBe(false);
    expect(getLastFallbackEmailErrors("")).toMatchObject({
      email: expect.stringContaining("Enter the support team email"),
    });
    expect(getLastFallbackEmailErrors("support@company")).toMatchObject({
      email: expect.stringContaining("valid email"),
    });
    expect(getLastFallbackEmailErrors("support@company.com\u0080")).toMatchObject({
      email: expect.stringContaining("valid email"),
    });
    expect(getLastFallbackEmailErrors("support@company.com")).toEqual({});
  });
});

describe("createEscalationRule", () => {
  it("returns an id that does not collide with the current rules", () => {
    expect(
      createEscalationRule([phoneRule({ id: "rule-1" }), phoneRule({ id: "rule-3" })]),
    ).toEqual({
      id: "rule-4",
      type: "phone",
      label: "",
      condition: "",
      phone: { number: "" },
    });
  });
});

describe("toStoredEscalationRule", () => {
  it("stores only the selected destination branch", () => {
    const stored = toStoredEscalationRule(
      phoneRule({
        sip: { targetType: "queue", targetValue: "7001", sipDomain: "", dtmf: "" },
      }),
    );

    expect(stored).toEqual({
      id: "rule-1",
      type: "phone",
      label: "Billing",
      condition: "Caller asks about invoices",
      phone: { number: "+60123456789" },
    });
  });
});
