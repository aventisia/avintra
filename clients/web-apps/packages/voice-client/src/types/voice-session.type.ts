export type VoiceSessionMode = "test" | "live";

export type VoiceNoiseCancellation = "none" | "auto" | "standard" | "telephony";

export type VoiceSessionRequest = {
  flowVersionId: string;
  mode: VoiceSessionMode;
};

export type VoiceSessionResponse = {
  roomName: string;
  serverUrl: string;
  clientToken: string;
  expiresIn: number;
  conversationId: string;
  agentName: string;
  /** The agent that starts the call; absent on older servers. */
  agent?: VoiceAgentIdentity | null;
  mode: VoiceSessionMode;
  noiseCancellation: VoiceNoiseCancellation;
  /** Tool-call cue to play while the agent runs a tool; absent or null when sound effects are off. */
  toolCallCueUrl?: string | null;
};

export type VoiceAgentRole = "primary" | "manager";

/** The agent that produced one voice response. */
export type VoiceAgentIdentity = {
  id: string;
  name: string;
  versionId: string;
  role: VoiceAgentRole;
  depth: number;
};

/** Transient handover indicator for the active call. */
export type VoiceHandoverState = {
  requestId: string;
  phase: "started" | "completed" | "failed";
  from: VoiceAgentIdentity;
  to: VoiceAgentIdentity;
  reason?: string;
  code?: string;
  message?: string;
};

export type VoiceCallState =
  "idle" | "connecting" | "listening" | "thinking" | "speaking" | "ended" | "error";

/** Whose voice a live audio level belongs to. */
export type VoiceAudioSource = "caller" | "agent";

export type VoiceToolCall = {
  name: string;
  /** Engine call id; the invocation and completion events of one call share it. */
  callId?: string;
  durationMs?: number;
  isRunning?: boolean;
};

export type VoiceTurnLatency = {
  speechToTextMs: number | null;
  endpointingMs: number | null;
  firstTokenMs: number | null;
  firstAudioMs: number | null;
  callerToSpeakingMs: number | null;
  ttftMs: number | null;
  durationMs: number | null;
};

export type VoiceCaptionTurn = {
  id: string;
  speaker: "caller" | "agent";
  text: string;
  createdAt?: string;
  isInterim?: boolean;
  toolCalls?: VoiceToolCall[];
  skillCalls?: string[];
  latency?: VoiceTurnLatency;
  /** Browser-measured caller speech end to first audible frame of this reply. */
  heardMs?: number;
  /** The agent that spoke this turn; absent on turns from older workers. */
  agent?: VoiceAgentIdentity;
  /** Handover divider shown before the manager's first reply. */
  handover?: VoiceHandoverState;
};

export type VoiceSessionError = { code: string; message: string; retryable: boolean };

export type VoiceConsentPurpose = "audio_recording";

export type VoiceConsentDecision =
  "pending" | "unclear" | "granted" | "declined" | "withdrawn" | "expired" | "grant_failed";

/** Latest server-authored consent state for one purpose. */
export type VoiceConsentState = { decision: VoiceConsentDecision; method: string };

export type VoiceEscalationDestinationType = "phone" | "sip";

export type VoiceEscalationPhase = "dialing" | "simulated" | "connected" | "failed";

/** Latest escalation attempt the worker reported for the current call. */
export type VoiceEscalationState = {
  phase: VoiceEscalationPhase;
  ruleId: string;
  destinationType: VoiceEscalationDestinationType;
  label: string;
  fallback: boolean;
  fallbackChain: string[];
  reason?: string;
};

export type VoiceCallSnapshot = {
  state: VoiceCallState;
  isActive: boolean;
  turns: VoiceCaptionTurn[];
  callMs: number;
  isMuted: boolean;
  error: VoiceSessionError | null;
  conversationId: string | null;
  needsAudioResume: boolean;
  /** The room lost its connection and LiveKit is rejoining. */
  isReconnecting: boolean;
  consents: Partial<Record<VoiceConsentPurpose, VoiceConsentState>>;
  toolCallCueUrl: string | null;
  escalation: VoiceEscalationState | null;
  /** The agent that owns the call now; null until the server reports one. */
  activeAgent: VoiceAgentIdentity | null;
  /** Live handover banner; cleared once the manager's first turn starts. */
  handover: VoiceHandoverState | null;
};

/** One turn's latency as published by the worker's `voice_turn_timing` payload. */
export type VoiceTurnTiming = {
  sttMs: number | null;
  llmFirstTokenMs: number | null;
  ttsFirstAudioMs: number | null;
  turnTotalMs: number | null;
  endpointingMs: number | null;
  callerToSpeakingMs: number | null;
  ttftMs: number | null;
  durationMs: number | null;
};

/** Browser-measured caller speech end (t0) to first audible agent frame (t9). */
export type VoiceTurnLatencySample = {
  conversationId: string | null;
  t0ToT9Ms: number;
  t0At: string;
  t9At: string;
};

/** Decoded event from the worker's `avintra.voice` data topic; `timestamp` is Unix seconds. */
export type VoiceServerEvent =
  | {
      type: "session.state";
      conversationId: string;
      state: string;
      previousState?: string;
    }
  | {
      type: "transcript.final";
      conversationId: string;
      role: "user" | "assistant";
      text: string;
      turnId?: number;
      /** The agent that produced an assistant turn. */
      agent?: VoiceAgentIdentity;
      timestamp?: number;
    }
  | {
      type: "agent.state";
      conversationId: string;
      agent: VoiceAgentIdentity;
      reason: "session_start" | "handover";
      timestamp?: number;
    }
  | {
      type: "handover.started";
      conversationId: string;
      requestId: string;
      from: VoiceAgentIdentity;
      to: VoiceAgentIdentity;
      reason: string;
      timestamp?: number;
    }
  | {
      type: "handover.completed";
      conversationId: string;
      requestId: string;
      from: VoiceAgentIdentity;
      to: VoiceAgentIdentity;
      timestamp?: number;
    }
  | {
      type: "handover.failed";
      conversationId: string;
      requestId: string;
      from: VoiceAgentIdentity;
      to: VoiceAgentIdentity;
      code: string;
      message: string;
      timestamp?: number;
    }
  | {
      type: "consent.state";
      conversationId: string;
      purpose: VoiceConsentPurpose;
      decision: VoiceConsentDecision;
      method: string;
      timestamp?: number;
    }
  | {
      type: "escalation.dialing";
      conversationId: string;
      ruleId: string;
      destinationType: VoiceEscalationDestinationType;
      label: string;
      fallback: boolean;
      reason?: string;
      timestamp?: number;
    }
  | {
      type: "escalation.simulated";
      conversationId: string;
      ruleId: string;
      destinationType: VoiceEscalationDestinationType;
      label: string;
      fallbackChain: string[];
      reason?: string;
      timestamp?: number;
    }
  | {
      type: "escalation.connected";
      conversationId: string;
      ruleId: string;
      destinationType: VoiceEscalationDestinationType;
      label: string;
      fallback: boolean;
      timestamp?: number;
    }
  | {
      type: "escalation.failed";
      conversationId: string;
      ruleId: string;
      destinationType: VoiceEscalationDestinationType;
      label: string;
      fallback: boolean;
      reason: string;
      timestamp?: number;
    }
  | {
      type: "transcript.interim";
      conversationId: string;
      role: "user";
      text: string;
      timestamp?: number;
    }
  | {
      type: "tool.call";
      conversationId: string;
      tool: unknown;
      turnId?: number;
      timestamp?: number;
    }
  | {
      type: "skill.call";
      conversationId: string;
      skill: string;
      turnId?: number;
      timestamp?: number;
    }
  | {
      type: "timing";
      conversationId: string;
      stage: "session" | "turn";
      durationMs?: number;
      turnId?: number;
      interrupted?: boolean;
      voiceTurnTiming?: VoiceTurnTiming;
      timestamp?: number;
    }
  | {
      type: "error";
      conversationId: string;
      code: string;
      message: string;
      retryable?: boolean;
      turnId?: number;
      timestamp?: number;
    }
  | {
      type: "session.closed";
      conversationId: string;
      code?: number;
      reason?: string;
      timestamp?: number;
    };
