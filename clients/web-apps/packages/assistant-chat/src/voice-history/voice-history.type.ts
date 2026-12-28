import type { VoiceAgentIdentity, VoiceTurnLatency } from "../types/voice-call.type";

export type VoiceHistoryMode = "test" | "live" | "not_recorded";

export type VoiceHistorySession = {
  schemaVersion: number;
  recorded: boolean;
  mode: VoiceHistoryMode;
  config: Record<string, unknown> | null;
};

export type VoiceHistoryTokens = {
  inputTokens: number;
  outputTokens: number;
  /** True when some replies reported no tokens. */
  isPartial: boolean;
};

export type VoiceHistoryModelTokens = {
  /** The model's name, or null when it was not recorded. */
  model: string | null;
  inputTokens: number;
  outputTokens: number;
};

/** How the call ended; `usage` covers realtime replies only. */
export type VoiceHistoryEnd = {
  reason?: string | null;
  endedAt?: string | null;
  usage?: (VoiceHistoryTokens & { models?: string[] | null }) | null;
};

/** What the AI reported about a finished call; results the agent did not select are null. */
export type VoiceHistoryAnalysis = {
  status: string;
  reason?: string | null;
  summary?: string | null;
  intent?: string | null;
  resolution?: string | null;
  satisfaction?: string | null;
  satisfactionReason?: string | null;
  followUps?: string[] | null;
  unansweredQuestions?: string[] | null;
  criteria?: { name: string; result: string; reason?: string | null }[];
  fields?: { name: string; value?: string | null }[];
  model?: string | null;
  inputTokens?: number;
  outputTokens?: number;
};

export type VoiceHistoryToolSummary = {
  name: string;
  firstItemId: string;
  runs: number;
  failures: number;
  averageMs: number | null;
};

export type VoiceHistoryOverview = {
  startedAt: string;
  durationMs: number;
  isInProgress: boolean;
  endReason: string | null;
  voiceSource: string | null;
  mode: VoiceHistoryMode;
  typicalReplyMs: number | null;
  slowestReplyMs: number | null;
  callerMessages: number;
  agentMessages: number;
  humanMessages: number;
  interruptions: number;
  tokens: (VoiceHistoryTokens & { models: VoiceHistoryModelTokens[] }) | null;
  tools: VoiceHistoryToolSummary[];
  handovers: { id: string; fromName: string; toName: string }[];
  hasHumanTakeover: boolean;
  analysis: VoiceHistoryAnalysis | null;
};

export type VoiceHistoryConversation = {
  id: string;
  flowVersionId?: string | null;
  channel?: string | null;
  voiceSource?: string | null;
  status?: string | null;
  createdOn: string;
  lastModifiedOn?: string | null;
  end?: VoiceHistoryEnd | null;
  analysis?: VoiceHistoryAnalysis | null;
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
  overview: VoiceHistoryOverview;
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
