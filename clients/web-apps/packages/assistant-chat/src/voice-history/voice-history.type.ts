import type { VoiceAgentIdentity, VoiceTurnLatency } from "../types/voice-call.type";

export type VoiceHistoryMode = "test" | "live" | "not_recorded";

export type VoiceHistorySession = {
  schemaVersion: number;
  recorded: boolean;
  mode: VoiceHistoryMode;
  config: Record<string, unknown> | null;
};

export type VoiceHistoryConversation = {
  id: string;
  flowVersionId?: string | null;
  channel?: string | null;
  voiceSource?: string | null;
  status?: string | null;
  createdOn: string;
  lastModifiedOn?: string | null;
};

export type VoiceHistoryMessageRow = {
  id: string;
  content: string;
  role: string;
  metadata?: Record<string, unknown> | null;
  createdOn: string;
};

export type VoiceHistoryItem =
  | {
      kind: "message";
      id: string;
      speaker: "caller" | "agent" | "human";
      text: string;
      createdAt: string;
      elapsedMs: number;
      agent?: VoiceAgentIdentity | null;
      latency?: VoiceTurnLatency | null;
      interrupted?: boolean;
      turnId?: number | null;
    }
  | {
      kind: "tool_call";
      id: string;
      callId: string;
      name: string;
      args?: Record<string, unknown> | null;
      status?: string | null;
      turnId?: number | null;
      agent?: VoiceAgentIdentity | null;
      createdAt: string;
      elapsedMs: number;
    }
  | {
      kind: "tool_result";
      id: string;
      callId: string;
      name: string;
      output: string;
      status?: string | null;
      durationMs?: number | null;
      createdAt: string;
      elapsedMs: number;
    }
  | {
      kind: "handover";
      id: string;
      requestId: string;
      phase: string;
      fromName: string;
      toName: string;
      reason?: string | null;
      createdAt: string;
      elapsedMs: number;
    }
  | {
      kind: "human_handoff";
      id: string;
      text: string;
      createdAt: string;
      elapsedMs: number;
    }
  | {
      kind: "system";
      id: string;
      text: string;
      createdAt: string;
      elapsedMs: number;
    };

export type VoiceHistoryEvent = {
  id: string;
  kind:
    "session" | "message" | "tool_call" | "tool_result" | "handover" | "human_handoff" | "system";
  title: string;
  description: string;
  elapsedMs: number;
  createdAt: string;
  correlationId: string;
};

export type VoiceHistoryViewModel = {
  items: VoiceHistoryItem[];
  events: VoiceHistoryEvent[];
  stats: {
    messages: number;
    userTurns: number;
    toolCalls: number;
    handovers: number;
    durationMs: number;
  };
  isEmpty: boolean;
  isLegacy: boolean;
  isReconstructed: boolean;
};
