import type { VoiceHistoryAnalysis } from "@avplatform/assistant-chat";

import type { ConversationMessageDto } from "./conversation.dto";

export interface VoiceHistoryConfigDto {
  schemaVersion: number;
  agentName: string;
  flowId: string;
  flowVersionId: string;
  engineMode: string;
  firstSpeaker: string;
  hasIntroduction: boolean;
  preemptiveGeneration: boolean;
  callRecording: boolean;
  callRecordingConsentRequired: boolean;
  noiseCancellation: string;
  llm: VoiceHistoryModelDto;
  stt: VoiceHistoryModelDto;
  tts: VoiceHistoryModelDto;
  realtime: VoiceHistoryModelDto;
  ttsVoice: VoiceHistoryVoiceDto;
  tools: VoiceHistoryToolDto[];
  knowledgeBase: VoiceHistoryKnowledgeBaseDto;
  skills: string[];
  maxShortTermTurns?: number | null;
  managerChain: VoiceHistoryManagerDto[];
  escalation: VoiceHistoryEscalationDto;
  redaction: VoiceHistoryRedactionDto;
  analysis?: VoiceHistoryAnalysisConfigDto | null;
}

export interface VoiceHistoryModelDto {
  provider?: string | null;
  model?: string | null;
  maxOutputTokens?: number | null;
  reasoningEffort?: string | null;
}

export interface VoiceHistoryVoiceDto {
  language?: string | null;
  voice?: string | null;
  speed: number;
}

export interface VoiceHistoryToolDto {
  tool?: string | null;
  actions: VoiceHistoryToolActionDto[];
}

export interface VoiceHistoryToolActionDto {
  action?: string | null;
  approval: string;
}

export interface VoiceHistoryKnowledgeBaseDto {
  names: string[];
  topK: number;
  sourceThreshold?: number | null;
}

export interface VoiceHistoryManagerDto {
  flowVersionId: string;
  flowId: string;
  agentName: string;
  engineMode?: string | null;
  llm?: VoiceHistoryModelDto | null;
  ttsVoice?: VoiceHistoryVoiceDto | null;
}

export interface VoiceHistoryEscalationDto {
  enabled: boolean;
  fallback: string;
  hasFallbackMessage: boolean;
  rules: VoiceHistoryEscalationRuleDto[];
}

export interface VoiceHistoryEscalationRuleDto {
  id: string;
  type: string;
  label: string;
}

export interface VoiceHistoryRedactionDto {
  enabled: boolean;
  categories: string[];
}

export interface VoiceHistoryAnalysisConfigDto {
  enabled: boolean;
  model: VoiceHistoryModelDto;
}

export interface VoiceHistorySessionDto {
  schemaVersion: number;
  recorded: boolean;
  mode: string;
  config?: VoiceHistoryConfigDto | null;
}

export interface VoiceHistoryConversationDto {
  id: string;
  flowVersionId?: string | null;
  channel: string;
  voiceSource: string;
  status: string;
  createdOn: string;
  lastModifiedOn: string;
  userId: string;
}

export interface VoiceHistoryUsageDto {
  inputTokens: number;
  outputTokens: number;
  isPartial: boolean;
  models?: string[];
}

export interface VoiceHistoryEndDto {
  reason?: string | null;
  endedAt?: string | null;
  usage?: VoiceHistoryUsageDto | null;
}

export interface VoiceConversationHistoryDto {
  conversation: VoiceHistoryConversationDto;
  session?: VoiceHistorySessionDto | null;
  end?: VoiceHistoryEndDto | null;
  analysis?: VoiceHistoryAnalysis | null;
  messages: ConversationMessageDto[];
}
