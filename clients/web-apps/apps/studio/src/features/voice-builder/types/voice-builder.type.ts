import type { Icon } from "@phosphor-icons/react";

export type VoiceBuilderSectionId =
  "prompt" | "engine" | "context" | "tools" | "pronunciation" | "handover" | "privacy";

export type VoiceReadinessCheck = {
  section: VoiceBuilderSectionId;
  label: string;
  hint: string;
  isReady: boolean;
};

export type VoiceAgentTemplate = {
  id: string;
  name: string;
  description: string;
  goal: string;
  role: string;
  instructions: string;
  introduction: string;
};

export type VoiceBuilderSectionMeta = {
  id: VoiceBuilderSectionId;
  label: string;
  description: string;
  icon: Icon;
};

export type VoiceEngineMode = "pipeline" | "realtime";

export type VoiceEngineStepId = "speechToText" | "languageModel" | "voice";

export type VoiceRealtimeModelConfig = {
  provider?: string;
  model?: string;
  credential_name?: string;
};

export type VoiceStageMark = "ready" | "todo" | "idle";

export type VoiceEscalationDestinationType = "phone" | "sip";

export type VoiceSipTargetType = "queue" | "did" | "extension" | "uri";

export type VoicePhoneDestination = {
  number: string;
};

export type VoiceSipDestination = {
  targetType: VoiceSipTargetType;
  targetValue: string;
  sipDomain: string;
  dtmf: string;
};

/** One escalation destination as stored on a rule; the unused type's values are absent. */
export type VoiceEscalationDestination = {
  type: VoiceEscalationDestinationType;
  phone?: VoicePhoneDestination;
  sip?: VoiceSipDestination;
};

/** One escalation rule in priority order, as stored in `__EscalationRules__Voice`. */
export type VoiceEscalationRule = {
  id: string;
  type: VoiceEscalationDestinationType;
  label: string;
  condition: string;
  phone?: VoicePhoneDestination;
  sip?: VoiceSipDestination;
  fallbackDestination?: VoiceEscalationDestination;
};

export type VoiceEscalationRuleErrors = {
  label?: string;
  condition?: string;
  number?: string;
  sipTargetValue?: string;
  sipDomain?: string;
  dtmf?: string;
  fallback?: string;
};

export type VoiceTelephonySettings = {
  credentialName: string;
  callerIdNumber: string;
  sipDomain: string;
  sipFromNumber: string;
};

export type VoiceTelephonyErrors = {
  callerIdNumber?: string;
  sipDomain?: string;
  sipFromNumber?: string;
};

export type VoicePromptStageId = "persona" | "instructions" | "opening" | "variables";
