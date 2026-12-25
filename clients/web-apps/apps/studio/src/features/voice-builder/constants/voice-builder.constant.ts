import {
  ArrowsLeftRightIcon,
  BookOpenTextIcon,
  ChartBarIcon,
  ChatTextIcon,
  CpuIcon,
  ShieldCheckIcon,
  WrenchIcon,
} from "@phosphor-icons/react";

import type {
  VoiceAgentTemplate,
  VoiceAnalysisFieldType,
  VoiceAnalysisResult,
  VoiceBuilderSectionId,
  VoiceBuilderSectionMeta,
  VoiceEngineMode,
  VoiceSipTargetType,
} from "../types/voice-builder.type";

export const VOICE_FIELDS = {
  goal: "__Goal__Voice",
  role: "__Role__Voice",
  instructions: "__Instructions__Voice",
  managerAgent: "__ManagerAgent__Voice",
  managerAgents: "__ManagerAgents__Voice",
  escalationEnabled: "__EscalationEnabled__Voice",
  escalationRules: "__EscalationRules__Voice",
  escalationDestination: "__EscalationDestination__Voice",
  escalationCondition: "__EscalationCondition__Voice",
  escalationFallback: "__EscalationFallback__Voice",
  escalationFallbackMessage: "__EscalationFallbackMessage__Voice",
  escalationLastFallbackEnabled: "__EscalationLastFallbackEnabled__Voice",
  escalationLastFallbackEmail: "__EscalationLastFallbackEmail__Voice",
  firstSpeaker: "__FirstSpeaker__Voice",
  introduction: "__Introduction__Voice",
  engineMode: "__EngineMode__Voice",
  preemptiveGeneration: "__PreemptiveGeneration__Voice",
  noiseCancellation: "__NoiseCancellation__Voice",
  callRecording: "__CallRecording__Voice",
  callRecordingConsentRequired: "__CallRecordingConsentRequired__Voice",
  languageModel: "__ModelConfig__Voice",
  realtimeModel: "__ModelConfig__RealtimeVoice",
  speechToText: "__ModelConfig__SpeechToText",
  textToSpeech: "__ModelConfig__TextToSpeech",
  voiceConfig: "__VoiceConfig__TextToSpeech",
  pipelineVoiceConfig: "__VoiceConfig__PipelineVoice",
  realtimeVoiceConfig: "__VoiceConfig__RealtimeVoice",
  variablesEnabled: "__VariablesEnabled__Voice",
  variables: "__Variables__Voice",
  redactionTranscriptEnabled: "__RedactionTranscriptEnabled__Voice",
  redactionRecordingEnabled: "__RedactionRecordingEnabled__Voice",
  redactionCategories: "__RedactionCategories__Voice",
  redactionModel: "__ModelConfig__Redaction",
  transcriptWebhookEnabled: "__TranscriptWebhookEnabled__Voice",
  transcriptWebhookUrl: "__TranscriptWebhookUrl__Voice",
  transcriptWebhookSecret: "__TranscriptWebhookSecret__Voice",
  analysisEnabled: "__AnalysisEnabled__Voice",
  analysisModel: "__ModelConfig__Analysis",
  analysisResults: "__AnalysisResults__Voice",
  analysisCriteria: "__AnalysisCriteria__Voice",
  analysisFields: "__AnalysisFields__Voice",
  knowledgeBases: "__KbConfig__Voice",
  skills: "__SkillsConfig__Voice",
  memory: "__MemoryConfig__Voice",
  tools: "__ToolsConfig__Voice",
} as const;

export const VOICE_OUTPUT_FIELDS: Record<
  VoiceEngineMode,
  { language: string; voice: string; speed: string }
> = {
  pipeline: {
    language: `${VOICE_FIELDS.pipelineVoiceConfig}.language`,
    voice: `${VOICE_FIELDS.pipelineVoiceConfig}.voice`,
    speed: `${VOICE_FIELDS.pipelineVoiceConfig}.speed`,
  },
  realtime: {
    language: `${VOICE_FIELDS.realtimeVoiceConfig}.language`,
    voice: `${VOICE_FIELDS.realtimeVoiceConfig}.voice`,
    speed: `${VOICE_FIELDS.realtimeVoiceConfig}.speed`,
  },
};

/** Provider, model, and credential fields each engine owns, cleared on save when it is not selected. */
export const VOICE_ENGINE_MODEL_FIELDS: Record<VoiceEngineMode, string[]> = {
  pipeline: [VOICE_FIELDS.speechToText, VOICE_FIELDS.languageModel, VOICE_FIELDS.textToSpeech],
  realtime: [VOICE_FIELDS.realtimeModel],
};

export const VOICE_ENGINE_LABELS: Record<VoiceEngineMode, string> = {
  pipeline: "Pipeline",
  realtime: "Realtime",
};

export const VOICE_BUILDER_SECTION_META: Record<VoiceBuilderSectionId, VoiceBuilderSectionMeta> = {
  prompt: {
    id: "prompt",
    label: "Prompt",
    icon: ChatTextIcon,
  },
  engine: {
    id: "engine",
    label: "Engine",
    icon: CpuIcon,
  },
  context: {
    id: "context",
    label: "Context",
    icon: BookOpenTextIcon,
  },
  tools: {
    id: "tools",
    label: "Tools",
    icon: WrenchIcon,
  },
  handover: {
    id: "handover",
    label: "Handover",
    icon: ArrowsLeftRightIcon,
  },
  privacy: {
    id: "privacy",
    label: "Privacy",
    icon: ShieldCheckIcon,
  },
  analysis: {
    id: "analysis",
    label: "Analysis",
    icon: ChartBarIcon,
  },
};

export const VOICE_BUILDER_SECTIONS = Object.values(VOICE_BUILDER_SECTION_META);

/** Backend publish-validation limits for escalation rules. */
export const VOICE_ESCALATION_LIMITS = {
  maxRules: 10,
  maxLabelLength: 60,
  maxConditionLength: 300,
  maxDtmfLength: 32,
  maxFallbackMessageLength: 500,
  maxLastFallbackEmailLength: 254,
} as const;

/** Backend publish-validation limits for call analysis; mirrors VoiceAgentAnalysisHelpers. */
export const VOICE_ANALYSIS_LIMITS = {
  maxItems: 10,
  maxStatementLength: 200,
  maxNameLength: 60,
  maxDescriptionLength: 300,
  minOptions: 2,
  maxOptions: 20,
} as const;

/** Standard results of call analysis, in display order. */
export const VOICE_ANALYSIS_RESULTS: Record<
  VoiceAnalysisResult,
  { label: string; description: string }
> = {
  summary: { label: "Call summary", description: "What happened, in a few sentences." },
  intent: { label: "Caller intent", description: "Why they called, in a short phrase." },
  resolution: {
    label: "Resolution status",
    description: "Resolved, partly resolved, not resolved or unclear.",
  },
  satisfaction: {
    label: "Customer satisfaction",
    description: "Satisfied, neutral, dissatisfied or unclear, with a reason.",
  },
  follow_ups: { label: "Follow-ups", description: "What was promised or still has to be done." },
  unanswered_questions: {
    label: "Unanswered questions",
    description: "What the agent could not answer.",
  },
};

export const VOICE_ANALYSIS_FIELD_TYPE_LABELS: Record<VoiceAnalysisFieldType, string> = {
  text: "Text",
  number: "Number",
  boolean: "Yes/No",
  list: "One of a list",
};

export const VOICE_SIP_TARGET_LABELS: Record<VoiceSipTargetType, string> = {
  queue: "Queue",
  did: "DID",
  extension: "Extension",
  uri: "Full SIP URI",
};

export const VOICE_AGENT_TEMPLATES: VoiceAgentTemplate[] = [
  {
    id: "receptionist",
    name: "Receptionist",
    description: "Answers questions, shares opening hours, and takes messages.",
    role: "You are the friendly front-desk receptionist for {{business_name}}.",
    goal: "Answer caller questions about the business and take a message when you cannot help.",
    instructions:
      "Keep every reply under two sentences. Read names and phone numbers back to confirm them. If the caller asks for a person, take a message with their name, number, and reason for calling.",
    introduction: "Thanks for calling {{business_name}}. How can I help you today?",
  },
  {
    id: "booking",
    name: "Booking",
    description: "Books, moves, and cancels appointments.",
    role: "You are the booking assistant for {{business_name}}.",
    goal: "Book, reschedule, or cancel the caller's appointment.",
    instructions:
      "Ask for the caller's name and preferred date before checking availability. Offer at most three time slots at a time. Repeat the final booking back before you end the call.",
    introduction:
      "Hi, this is the booking line for {{business_name}}. Are you looking to book, move, or cancel an appointment?",
  },
  {
    id: "support-triage",
    name: "Support triage",
    description: "Works out the problem and flags urgent calls for a person.",
    role: "You are the first-line support agent for {{business_name}}.",
    goal: "Understand the caller's problem, solve simple issues, and flag urgent ones for a person.",
    instructions:
      "Ask one question at a time. Search the knowledge base before answering product questions. If the caller reports an outage or a safety issue, tell them a person will call back within 15 minutes.",
    introduction: "You've reached {{business_name}} support. What can I help you with?",
  },
];
