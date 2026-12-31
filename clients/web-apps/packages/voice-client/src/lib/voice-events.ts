import type {
  VoiceAgentIdentity,
  VoiceAgentRole,
  VoiceCallSnapshot,
  VoiceCallState,
  VoiceCaptionTurn,
  VoiceConnectionTiming,
  VoiceConsentDecision,
  VoiceConsentPurpose,
  VoiceEscalationDestinationType,
  VoiceEscalationPhase,
  VoiceEscalationState,
  VoiceHandoverState,
  VoiceNoiseFilterStatus,
  VoiceServerEvent,
  VoiceToolCall,
  VoiceTurnLatency,
  VoiceTurnTiming,
} from "../types/voice-session.type";

export const VOICE_EVENT_TOPIC = "avintra.voice";

const CALLER_TURN_PREFIX = "caller";
const AGENT_TURN_PREFIX = "turn";
const FALLBACK_TOOL_NAME = "Tool";
const FALLBACK_SKILL_NAME = "Skill";

const ESCALATION_DESTINATION_TYPES: ReadonlySet<string> = new Set<VoiceEscalationDestinationType>([
  "phone",
  "sip",
]);

const CONSENT_PURPOSES: ReadonlySet<string> = new Set<VoiceConsentPurpose>(["audio_recording"]);

const CONSENT_DECISIONS: ReadonlySet<string> = new Set<VoiceConsentDecision>([
  "pending",
  "unclear",
  "granted",
  "declined",
  "withdrawn",
  "expired",
  "grant_failed",
]);

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

const isNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);

const toNumber = (value: unknown): number | undefined => (isNumber(value) ? value : undefined);

const toString = (value: unknown): string | undefined =>
  typeof value === "string" ? value : undefined;

const toNullableNumber = (value: unknown): number | null => (isNumber(value) ? value : null);

const toNullableBoolean = (value: unknown): boolean | null =>
  typeof value === "boolean" ? value : null;

const toNullableString = (value: unknown): string | null =>
  typeof value === "string" ? value : null;

const optionalField = <K extends string, V>(key: K, value: V | undefined): Partial<Record<K, V>> =>
  value === undefined ? {} : ({ [key]: value } as Record<K, V>);

const toVoiceTurnTiming = (value: unknown): VoiceTurnTiming | undefined => {
  if (!isRecord(value)) return undefined;
  return {
    sttMs: toNullableNumber(value.stt_ms),
    llmFirstTokenMs: toNullableNumber(value.llm_first_token_ms),
    ttsFirstAudioMs: toNullableNumber(value.tts_first_audio_ms),
    turnTotalMs: toNullableNumber(value.turn_total_ms),
    endpointingMs: toNullableNumber(value.endpointing_ms),
    callerToSpeakingMs: toNullableNumber(value.caller_to_speaking_ms),
    ttftMs: toNullableNumber(value.ttft_ms),
    durationMs: toNullableNumber(value.duration_ms),
    ...optionalField("engine", toMaybeName(value.engine)),
    ...optionalField("turnKind", toMaybeName(value.turn_kind)),
    ...optionalField(
      "turnIndex",
      value.turn_index === undefined ? undefined : toNullableNumber(value.turn_index),
    ),
    ...optionalField(
      "firstDeltaMs",
      value.first_delta_ms === undefined ? undefined : toNullableNumber(value.first_delta_ms),
    ),
    ...optionalField(
      "reference",
      value.reference === undefined ? undefined : toNullableString(value.reference),
    ),
    ...optionalField(
      "transcriptToSpeakingMs",
      value.transcript_to_speaking_ms === undefined
        ? undefined
        : toNullableNumber(value.transcript_to_speaking_ms),
    ),
    ...optionalField(
      "t1VadEndMs",
      value.t1_vad_end_ms === undefined ? undefined : toNullableNumber(value.t1_vad_end_ms),
    ),
    ...optionalField(
      "t2EotMs",
      value.t2_eot_ms === undefined ? undefined : toNullableNumber(value.t2_eot_ms),
    ),
    ...optionalField(
      "t3SttFinalMs",
      value.t3_stt_final_ms === undefined ? undefined : toNullableNumber(value.t3_stt_final_ms),
    ),
    ...optionalField(
      "t4LlmStartMs",
      value.t4_llm_start_ms === undefined ? undefined : toNullableNumber(value.t4_llm_start_ms),
    ),
    ...optionalField(
      "t5FirstTokenMs",
      value.t5_first_token_ms === undefined ? undefined : toNullableNumber(value.t5_first_token_ms),
    ),
    ...optionalField(
      "t6TtsStartMs",
      value.t6_tts_start_ms === undefined ? undefined : toNullableNumber(value.t6_tts_start_ms),
    ),
    ...optionalField(
      "t7FirstTtsFrameMs",
      value.t7_first_tts_frame_ms === undefined
        ? undefined
        : toNullableNumber(value.t7_first_tts_frame_ms),
    ),
    ...optionalField(
      "t8FirstPublishMs",
      value.t8_first_publish_ms === undefined
        ? undefined
        : toNullableNumber(value.t8_first_publish_ms),
    ),
    ...optionalField(
      "ttsStreamed",
      value.tts_streamed === undefined ? undefined : toNullableBoolean(value.tts_streamed),
    ),
  };
};

const toVoiceConnectionTiming = (value: unknown): VoiceConnectionTiming | undefined => {
  if (!isRecord(value)) return undefined;
  return {
    dispatchWaitMs: toNullableNumber(value.dispatch_wait_ms),
    connectMs: toNullableNumber(value.connect_ms),
    settingsMs: toNullableNumber(value.settings_ms),
    callerJoinMs: toNullableNumber(value.caller_join_ms),
    agentStartMs: toNullableNumber(value.agent_start_ms),
    totalMs: toNullableNumber(value.total_ms),
  };
};

const toStartedNoiseFilter = (value: unknown): VoiceNoiseFilterStatus | undefined => {
  const mode = toString(value);
  if (mode === undefined) return undefined;
  return mode === "standard" ? "learning" : "off";
};

const toNoiseFilterStatus = (value: unknown): VoiceNoiseFilterStatus | null => {
  const status = toString(value);
  return status === "learning" || status === "on" || status === "behind" || status === "off"
    ? status
    : null;
};

const toStringList = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];

const toAgentRole = (value: unknown): VoiceAgentRole | null => {
  const role = toString(value)?.toLowerCase();
  return role === "primary" || role === "manager" ? role : null;
};

const toAgentIdentity = (value: unknown): VoiceAgentIdentity | undefined => {
  if (!isRecord(value)) return undefined;
  const id = toString(value.id);
  const role = toAgentRole(value.role);
  const depth = toNumber(value.depth);
  if (id === undefined || role === null || depth === undefined) return undefined;
  return {
    id,
    name: toString(value.name) ?? "",
    versionId: toString(value.versionId) ?? "",
    role,
    depth,
  };
};

const readHandoverIdentities = (
  payload: Record<string, unknown>,
): { requestId: string; from: VoiceAgentIdentity; to: VoiceAgentIdentity } | null => {
  const requestId = toString(payload.requestId);
  const from = toAgentIdentity(payload.from);
  const to = toAgentIdentity(payload.to);
  if (requestId === undefined || from === undefined || to === undefined) return null;
  return { requestId, from, to };
};

const toEscalationDestinationType = (value: unknown): VoiceEscalationDestinationType | null => {
  const type = toString(value)?.toLowerCase();
  return type && ESCALATION_DESTINATION_TYPES.has(type)
    ? (type as VoiceEscalationDestinationType)
    : null;
};

const readEscalationAttempt = (payload: Record<string, unknown>) => {
  const ruleId = toString(payload.ruleId);
  const destinationType = toEscalationDestinationType(payload.destinationType);
  if (ruleId === undefined || destinationType === null) return null;
  return {
    ruleId,
    destinationType,
    label: toString(payload.label) ?? "",
    fallback: payload.fallback === true,
  };
};

const toEscalationState = (
  phase: VoiceEscalationPhase,
  event: {
    ruleId: string;
    destinationType: VoiceEscalationDestinationType;
    label: string;
    reason?: string;
    humanIdentity?: string;
  },
  fallback = false,
  fallbackChain: string[] = [],
): VoiceEscalationState => ({
  phase,
  ruleId: event.ruleId,
  destinationType: event.destinationType,
  label: event.label,
  fallback,
  fallbackChain,
  ...(event.reason !== undefined ? { reason: event.reason } : {}),
  ...(event.humanIdentity !== undefined ? { humanIdentity: event.humanIdentity } : {}),
});

/**
 * Decodes one `avintra.voice` data packet. Malformed payloads, unknown event
 * types, and other topics return `null` so callers can ignore them.
 */
export const parseVoiceEvent = (data: Uint8Array, topic?: string): VoiceServerEvent | null => {
  if (topic !== undefined && topic !== VOICE_EVENT_TOPIC) return null;

  let payload: unknown;
  try {
    payload = JSON.parse(new TextDecoder().decode(data));
  } catch {
    return null;
  }

  if (!isRecord(payload)) return null;

  const type = toString(payload.type);
  const conversationId = toString(payload.conversationId);
  if (!type || !conversationId) return null;

  const timestamp = toUnixSeconds(payload.timestamp);

  switch (type) {
    case "session.state": {
      const state = toString(payload.state);
      if (!state) return null;
      return { type, conversationId, state, previousState: toString(payload.previousState) };
    }
    case "transcript.final": {
      const role = payload.role;
      const text = toString(payload.text);
      if ((role !== "user" && role !== "assistant") || text === undefined) return null;
      return {
        type,
        conversationId,
        role,
        text,
        turnId: toNumber(payload.turnId),
        agent: toAgentIdentity(payload.agent),
        timestamp,
      };
    }
    case "agent.state": {
      const agent = toAgentIdentity(payload.agent);
      const reason = payload.reason;
      if (!agent || (reason !== "session_start" && reason !== "handover")) return null;
      return { type, conversationId, agent, reason, timestamp };
    }
    case "handover.started": {
      const identities = readHandoverIdentities(payload);
      if (!identities) return null;
      return {
        type,
        conversationId,
        ...identities,
        reason: toString(payload.reason) ?? "",
        timestamp,
      };
    }
    case "handover.completed": {
      const identities = readHandoverIdentities(payload);
      if (!identities) return null;
      return { type, conversationId, ...identities, timestamp };
    }
    case "handover.failed": {
      const identities = readHandoverIdentities(payload);
      if (!identities) return null;
      return {
        type,
        conversationId,
        ...identities,
        code: toString(payload.code) ?? "handover_failed",
        message: toString(payload.message) ?? "The handover could not be completed.",
        timestamp,
      };
    }
    case "handover.expired": {
      const identities = readHandoverIdentities(payload);
      if (!identities) return null;
      return { type, conversationId, ...identities, timestamp };
    }
    case "handover.reask": {
      const identities = readHandoverIdentities(payload);
      if (!identities) return null;
      return {
        type,
        conversationId,
        ...identities,
        attempt: toNumber(payload.attempt) ?? 0,
        question: toString(payload.question) ?? "",
        timestamp,
      };
    }
    case "transcript.interim": {
      const text = toString(payload.text);
      if (payload.role !== "user" || text === undefined) return null;
      return { type, conversationId, role: "user", text, timestamp };
    }
    case "consent.state": {
      const purpose = payload.purpose;
      const decision = payload.decision;
      if (
        typeof purpose !== "string" ||
        !CONSENT_PURPOSES.has(purpose) ||
        typeof decision !== "string" ||
        !CONSENT_DECISIONS.has(decision)
      ) {
        return null;
      }
      return {
        type,
        conversationId,
        purpose: purpose as VoiceConsentPurpose,
        decision: decision as VoiceConsentDecision,
        method: toString(payload.method) ?? "voice",
        timestamp,
      };
    }
    case "escalation.dialing": {
      const attempt = readEscalationAttempt(payload);
      if (!attempt) return null;
      return {
        type,
        conversationId,
        ...attempt,
        reason: toString(payload.reason),
        timestamp,
      };
    }
    case "escalation.simulated": {
      const attempt = readEscalationAttempt(payload);
      if (!attempt) return null;
      return {
        type,
        conversationId,
        ruleId: attempt.ruleId,
        destinationType: attempt.destinationType,
        label: attempt.label,
        fallbackChain: toStringList(payload.fallbackChain),
        reason: toString(payload.reason),
        timestamp,
      };
    }
    case "escalation.connected": {
      const attempt = readEscalationAttempt(payload);
      if (!attempt) return null;
      const humanIdentity = toString(payload.humanIdentity);
      return {
        type,
        conversationId,
        ...attempt,
        ...(humanIdentity !== undefined ? { humanIdentity } : {}),
        timestamp,
      };
    }
    case "escalation.ended": {
      const attempt = readEscalationAttempt(payload);
      if (!attempt) return null;
      return {
        type,
        conversationId,
        ruleId: attempt.ruleId,
        destinationType: attempt.destinationType,
        label: attempt.label,
        timestamp,
      };
    }
    case "escalation.failed": {
      const attempt = readEscalationAttempt(payload);
      if (!attempt) return null;
      return {
        type,
        conversationId,
        ...attempt,
        reason: toString(payload.reason) ?? "escalation_failed",
        timestamp,
      };
    }
    case "escalation.declined": {
      const attempt = readEscalationAttempt(payload);
      if (!attempt) return null;
      return {
        type,
        conversationId,
        ...attempt,
        timestamp,
      };
    }
    case "tool.call":
      return {
        type,
        conversationId,
        tool: payload.tool,
        turnId: toNumber(payload.turnId),
        timestamp,
      };
    case "skill.call":
      return {
        type,
        conversationId,
        skill: getName(payload.skill, FALLBACK_SKILL_NAME),
        turnId: toNumber(payload.turnId),
        timestamp,
      };
    case "timing": {
      const stage = payload.stage;
      if (stage !== "session" && stage !== "connection" && stage !== "turn") return null;
      return {
        type,
        conversationId,
        stage,
        durationMs: toNumber(payload.durationMs),
        turnId: toNumber(payload.turnId),
        firstDeltaMs: toNumber(payload.firstDeltaMs),
        interrupted: payload.interrupted === true,
        voiceTurnTiming: toVoiceTurnTiming(payload.voice_turn_timing),
        voiceConnectionTiming: toVoiceConnectionTiming(payload.voice_connection_timing),
        ...optionalField("noiseFilterStatus", toStartedNoiseFilter(payload.noiseCancellation)),
        timestamp,
      };
    }
    case "noise_cancellation.state": {
      const status = toNoiseFilterStatus(payload.state);
      return status && { type, conversationId, status, timestamp };
    }
    case "error":
      return {
        type,
        conversationId,
        code: toString(payload.code) ?? "error",
        message: toString(payload.message) ?? "The voice session reported an error.",
        retryable: payload.retryable === true,
        turnId: toNumber(payload.turnId),
        timestamp,
      };
    case "session.closed":
      return {
        type,
        conversationId,
        code: toNumber(payload.code),
        reason: toString(payload.reason),
        timestamp,
      };
    default:
      return null;
  }
};

const mapSessionState = (state: string): VoiceCallState | null => {
  switch (state) {
    case "connecting":
      return "connecting";
    case "idle":
    case "listening":
      return "listening";
    case "processing":
      return "thinking";
    case "speaking":
      return "speaking";
    case "transferred":
      return "transferred";
    default:
      return null;
  }
};

const agentTurnId = (turnId: number) => `${AGENT_TURN_PREFIX}-${turnId}`;

const nextTurnId = (turns: VoiceCaptionTurn[], prefix: string): string => {
  let suffix = turns.length + 1;
  while (turns.some((turn) => turn.id === `${prefix}-${suffix}`)) suffix += 1;
  return `${prefix}-${suffix}`;
};

const isReplyPlaceholder = (turn: VoiceCaptionTurn): boolean =>
  turn.speaker === "agent" && !turn.text && !turn.handover;

const lastPlaceholderIndex = (turns: VoiceCaptionTurn[]): number => {
  const last = turns.length - 1;
  return last >= 0 && isReplyPlaceholder(turns[last]) ? last : -1;
};

const lastReplyIndex = (turns: VoiceCaptionTurn[]): number => {
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    if (turns[index].speaker === "agent" && turns[index].text) return index;
  }
  return -1;
};

// IMPORTANT NOTE: the worker drops empty finals, so a partial caption can be
// abandoned; once the agent has replied below it, it is never finalized.
const dropStaleInterims = (turns: VoiceCaptionTurn[]): VoiceCaptionTurn[] => {
  const replyIndex = lastReplyIndex(turns);
  return turns.filter((turn, index) => !turn.isInterim || index > replyIndex);
};

const dropInterims = (turns: VoiceCaptionTurn[]): VoiceCaptionTurn[] =>
  turns.some((turn) => turn.isInterim) ? turns.filter((turn) => !turn.isInterim) : turns;

const lastInterimIndex = (turns: VoiceCaptionTurn[]): number => {
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    const turn = turns[index];
    if (turn.speaker === "caller" && turn.isInterim) return index;
  }
  return -1;
};

const replaceTurn = (
  turns: VoiceCaptionTurn[],
  index: number,
  turn: VoiceCaptionTurn,
): VoiceCaptionTurn[] => turns.map((current, position) => (position === index ? turn : current));

const toMaybeName = (value: unknown): string | undefined => {
  const name = toString(value)?.trim();
  return name ? name : undefined;
};

const getName = (value: unknown, fallback: string): string => {
  if (typeof value === "string") return value.trim() || fallback;
  if (isRecord(value)) {
    for (const key of ["name", "tool", "tool_name"]) {
      const name = toMaybeName(value[key]);
      if (name) return name;
    }
  }
  return fallback;
};

const getToolName = (tool: unknown): string => getName(tool, FALLBACK_TOOL_NAME);

const getToolCallId = (tool: unknown): string | undefined =>
  isRecord(tool) ? (toMaybeName(tool.tool_call_id) ?? toMaybeName(tool.call_id)) : undefined;

const isToolCallFinished = (tool: unknown): boolean => isRecord(tool) && tool.status !== undefined;

const getToolStatus = (tool: unknown): string | undefined =>
  isRecord(tool) ? toMaybeName(tool.status) : undefined;

const getToolContent = (tool: unknown): string | undefined =>
  isRecord(tool) ? toString(tool.content) : undefined;

const getToolDuration = (tool: unknown): number | undefined =>
  isRecord(tool) ? (toNumber(tool.duration_ms) ?? toNumber(tool.durationMs)) : undefined;

const toUnixSeconds = (value: unknown): number | undefined => {
  const timestamp = toNumber(value);
  if (timestamp === undefined) return undefined;
  return timestamp > 1e11 ? timestamp / 1000 : timestamp;
};

const toCreatedAt = (timestamp: number | undefined): string | undefined => {
  if (timestamp === undefined) return undefined;
  const date = new Date(timestamp * 1000);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
};

const withCreatedAt = (timestamp: number | undefined): { createdAt?: string } => {
  const createdAt = toCreatedAt(timestamp);
  return createdAt ? { createdAt } : {};
};

const toLatency = (timing?: VoiceTurnTiming, firstDeltaMs?: number): VoiceTurnLatency | null => {
  if (!timing) return null;
  const latency: VoiceTurnLatency = {
    speechToTextMs: timing.sttMs,
    endpointingMs: timing.endpointingMs,
    firstTokenMs: timing.llmFirstTokenMs,
    firstAudioMs: timing.ttsFirstAudioMs,
    callerToSpeakingMs: timing.callerToSpeakingMs,
    ttftMs: timing.ttftMs,
    durationMs: timing.durationMs,
    ...optionalField("engine", timing.engine),
    ...optionalField("turnKind", timing.turnKind),
    ...optionalField("turnIndex", timing.turnIndex),
    ...optionalField(
      "firstDeltaMs",
      timing.firstDeltaMs !== undefined ? timing.firstDeltaMs : firstDeltaMs,
    ),
    ...optionalField("t1VadEndMs", timing.t1VadEndMs),
    ...optionalField("t2EotMs", timing.t2EotMs),
    ...optionalField("t3SttFinalMs", timing.t3SttFinalMs),
    ...optionalField("t4LlmStartMs", timing.t4LlmStartMs),
    ...optionalField("t5FirstTokenMs", timing.t5FirstTokenMs),
    ...optionalField("t6TtsStartMs", timing.t6TtsStartMs),
    ...optionalField("t7FirstTtsFrameMs", timing.t7FirstTtsFrameMs),
    ...optionalField("t8FirstPublishMs", timing.t8FirstPublishMs),
    ...optionalField("ttsStreamed", timing.ttsStreamed),
  };
  return Object.values(latency).some(
    (value) => isNumber(value) || (typeof value === "string" && value !== ""),
  )
    ? latency
    : null;
};

const findAnnotationTurnIndex = (turns: VoiceCaptionTurn[], turnId: number | undefined): number => {
  if (turnId !== undefined) return turns.findIndex((turn) => turn.id === agentTurnId(turnId));
  return lastPlaceholderIndex(turns);
};

const appendToolCall = (
  snapshot: VoiceCallSnapshot,
  tool: unknown,
  turnId: number | undefined,
  timestamp: number | undefined,
): VoiceCallSnapshot => {
  const name = getToolName(tool);
  const callId = getToolCallId(tool);
  const finished = isToolCallFinished(tool);
  const status = getToolStatus(tool);
  const content = getToolContent(tool);
  const durationMs = getToolDuration(tool);
  const details = {
    ...(status ? { status } : {}),
    ...(content !== undefined ? { content } : {}),
    ...(durationMs !== undefined ? { durationMs } : {}),
  };
  const index = findAnnotationTurnIndex(snapshot.turns, turnId);

  if (index === -1) {
    const placeholder: VoiceCaptionTurn = {
      id:
        turnId !== undefined ? agentTurnId(turnId) : nextTurnId(snapshot.turns, AGENT_TURN_PREFIX),
      speaker: "agent",
      text: "",
      toolCalls: [{ name, ...(callId ? { callId } : {}), ...details, isRunning: !finished }],
      ...withCreatedAt(timestamp),
    };
    return { ...snapshot, turns: [...snapshot.turns, placeholder] };
  }

  const turn = snapshot.turns[index];
  const createdAt = turn.createdAt ?? toCreatedAt(timestamp);
  const existingIndex = callId
    ? (turn.toolCalls ?? []).findIndex((toolCall) => toolCall.callId === callId)
    : -1;

  if (existingIndex !== -1) {
    return {
      ...snapshot,
      turns: replaceTurn(snapshot.turns, index, {
        ...turn,
        toolCalls: (turn.toolCalls ?? []).map((toolCall, position) =>
          position === existingIndex
            ? {
                ...toolCall,
                ...(name !== FALLBACK_TOOL_NAME ? { name } : {}),
                ...details,
                ...(finished ? { isRunning: false } : {}),
              }
            : toolCall,
        ),
      }),
    };
  }

  const toolCall: VoiceToolCall = {
    name,
    ...(callId ? { callId } : {}),
    ...details,
    ...((!turn.text || Boolean(callId)) && !finished ? { isRunning: true } : {}),
  };
  return {
    ...snapshot,
    turns: replaceTurn(snapshot.turns, index, {
      ...turn,
      ...(createdAt ? { createdAt } : {}),
      toolCalls: [...(turn.toolCalls ?? []), toolCall],
    }),
  };
};

const appendSkillCall = (
  snapshot: VoiceCallSnapshot,
  name: string,
  turnId: number | undefined,
  timestamp: number | undefined,
): VoiceCallSnapshot => {
  const index = findAnnotationTurnIndex(snapshot.turns, turnId);

  if (index === -1) {
    const placeholder: VoiceCaptionTurn = {
      id:
        turnId !== undefined ? agentTurnId(turnId) : nextTurnId(snapshot.turns, AGENT_TURN_PREFIX),
      speaker: "agent",
      text: "",
      skillCalls: [name],
      ...withCreatedAt(timestamp),
    };
    return { ...snapshot, turns: [...snapshot.turns, placeholder] };
  }

  const turn = snapshot.turns[index];
  const createdAt = turn.createdAt ?? toCreatedAt(timestamp);
  return {
    ...snapshot,
    turns: replaceTurn(snapshot.turns, index, {
      ...turn,
      ...(createdAt ? { createdAt } : {}),
      skillCalls: [...(turn.skillCalls ?? []), name],
    }),
  };
};

const appendCallerTurn = (
  turns: VoiceCaptionTurn[],
  turn: VoiceCaptionTurn,
): VoiceCaptionTurn[] => {
  const last = turns[turns.length - 1];
  // IMPORTANT NOTE: an annotation placeholder created before the caller spoke
  // belongs to the reply that follows, not above the utterance.
  const pendingReply = last ? isReplyPlaceholder(last) : false;
  return pendingReply ? [...turns.slice(0, -1), turn, last] : [...turns, turn];
};

const finalizeCallerTurn = (
  turns: VoiceCaptionTurn[],
  callerTurn: VoiceCaptionTurn,
): VoiceCaptionTurn[] => {
  const finalized: VoiceCaptionTurn[] = [];
  let replaced = false;

  // IMPORTANT NOTE: only the newest interim is the live caption; older ones are
  // abandoned revisions that must not outlive the final transcript.
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    const turn = turns[index];
    if (!turn.isInterim) {
      finalized.unshift(turn);
    } else if (!replaced) {
      const createdAt = turn.createdAt ?? callerTurn.createdAt;
      finalized.unshift(createdAt ? { ...callerTurn, createdAt } : callerTurn);
      replaced = true;
    }
  }

  return replaced ? finalized : appendCallerTurn(turns, callerTurn);
};

const appendCallerInterim = (
  snapshot: VoiceCallSnapshot,
  event: VoiceServerEvent,
): VoiceCallSnapshot => {
  if (event.type !== "transcript.interim") return snapshot;

  const text = event.text.trim();
  if (!text) return snapshot;

  const turns = dropStaleInterims(snapshot.turns);
  const interimIndex = lastInterimIndex(turns);
  if (interimIndex !== -1) {
    return {
      ...snapshot,
      turns: replaceTurn(turns, interimIndex, { ...turns[interimIndex], text }),
    };
  }

  return {
    ...snapshot,
    turns: appendCallerTurn(turns, {
      id: nextTurnId(turns, `${CALLER_TURN_PREFIX}-interim`),
      speaker: "caller",
      text,
      isInterim: true,
      ...withCreatedAt(event.timestamp),
    }),
  };
};

const appendTranscript = (snapshot: VoiceCallSnapshot, event: VoiceServerEvent) => {
  if (event.type !== "transcript.final") return snapshot;

  const text = event.text.trim();
  if (!text) return snapshot;

  if (event.role === "user") {
    const turns = dropStaleInterims(snapshot.turns);
    return {
      ...snapshot,
      error: null,
      turns: finalizeCallerTurn(turns, {
        id: nextTurnId(turns, CALLER_TURN_PREFIX),
        speaker: "caller",
        text,
        ...withCreatedAt(event.timestamp),
      }),
    };
  }

  const id = event.turnId !== undefined ? agentTurnId(event.turnId) : null;
  const matchingIndex = id !== null ? snapshot.turns.findIndex((turn) => turn.id === id) : -1;
  const placeholderIndex = matchingIndex === -1 ? lastPlaceholderIndex(snapshot.turns) : -1;
  const index = matchingIndex !== -1 ? matchingIndex : placeholderIndex;
  const handover = event.agent ? null : snapshot.handover;

  if (index === -1) {
    const agentTurn: VoiceCaptionTurn = {
      id: id ?? nextTurnId(snapshot.turns, AGENT_TURN_PREFIX),
      speaker: "agent",
      text,
      agent: event.agent,
      ...withCreatedAt(event.timestamp),
    };
    return { ...snapshot, handover, turns: [...snapshot.turns, agentTurn] };
  }

  const turn = snapshot.turns[index];
  const createdAt = turn.createdAt ?? toCreatedAt(event.timestamp);
  return {
    ...snapshot,
    handover,
    turns: replaceTurn(snapshot.turns, index, {
      ...turn,
      id: id ?? turn.id,
      text,
      agent: event.agent ?? turn.agent,
      ...(createdAt ? { createdAt } : {}),
      toolCalls: turn.toolCalls?.map((toolCall) => ({ ...toolCall, isRunning: false })),
    }),
  };
};

const appendLatency = (snapshot: VoiceCallSnapshot, event: VoiceServerEvent): VoiceCallSnapshot => {
  if (event.type !== "timing" || event.stage !== "turn" || event.interrupted) return snapshot;

  const latency = toLatency(event.voiceTurnTiming, event.firstDeltaMs);
  if (!latency) return snapshot;

  const id = event.turnId !== undefined ? agentTurnId(event.turnId) : null;
  const index =
    id === null
      ? lastPlaceholderIndex(snapshot.turns)
      : snapshot.turns.findIndex((turn) => turn.id === id);

  if (index === -1) return snapshot;

  const turn = snapshot.turns[index];
  const createdAt = turn.createdAt ?? toCreatedAt(event.timestamp);
  return {
    ...snapshot,
    turns: replaceTurn(snapshot.turns, index, {
      ...turn,
      ...(createdAt ? { createdAt } : {}),
      latency,
    }),
  };
};

const CLOSE_MESSAGES: Record<number, string> = {
  1011: "The voice service ran into a problem and ended the call. Try again in a moment.",
  4400: "The call ended because this agent's voice settings are invalid or not supported. Check the voice settings, then try again.",
  4403: "The call ended because the voice service could not use this agent's model credentials. Check the credentials, then try again.",
};

const UNEXPECTED_CLOSE_MESSAGE = "The call ended unexpectedly. Try again.";

const applyClosedEvent = (
  snapshot: VoiceCallSnapshot,
  event: VoiceServerEvent,
): VoiceCallSnapshot => {
  if (event.type !== "session.closed") return snapshot;

  const closed = {
    ...snapshot,
    isActive: false,
    needsAudioResume: false,
    isReconnecting: false,
    escalation: null,
    handover: null,
    turns: dropInterims(snapshot.turns),
  };

  if (event.code === 1000) return { ...closed, state: "ended" };

  const code = event.code !== undefined ? String(event.code) : "unknown";
  // IMPORTANT NOTE: the worker reports its own error just before a failed
  // close; that message names the cause, the close code does not.
  const message =
    snapshot.error?.message ??
    (event.code !== undefined ? CLOSE_MESSAGES[event.code] : undefined) ??
    UNEXPECTED_CLOSE_MESSAGE;
  return { ...closed, state: "error", error: { code, message, retryable: false } };
};

/** The snapshot after the caller hangs up: inactive, with no partial captions left behind. */
export const toEndedVoiceCallSnapshot = (snapshot: VoiceCallSnapshot): VoiceCallSnapshot => ({
  ...snapshot,
  state: "ended",
  isActive: false,
  isMuted: false,
  needsAudioResume: false,
  isReconnecting: false,
  escalation: null,
  handover: null,
  turns: dropInterims(snapshot.turns),
});

/**
 * Puts a browser-measured wait on the agent reply after the caller's latest turn;
 * null while that reply has not arrived or already has one.
 */
export const attachHeardMs = (
  snapshot: VoiceCallSnapshot,
  heardMs: number,
): VoiceCallSnapshot | null => {
  const callerIndex = snapshot.turns.reduce(
    (last, turn, index) => (turn.speaker === "caller" ? index : last),
    -1,
  );
  let replyIndex = -1;
  for (let index = snapshot.turns.length - 1; index >= 0; index -= 1) {
    const turn = snapshot.turns[index];
    if (turn.speaker === "agent" && !turn.handover) {
      replyIndex = index;
      break;
    }
  }
  if (callerIndex < 0 || replyIndex < callerIndex) return null;
  if (snapshot.turns[replyIndex].heardMs !== undefined) return null;

  return {
    ...snapshot,
    turns: snapshot.turns.map((turn, index) =>
      index === replyIndex ? { ...turn, heardMs } : turn,
    ),
  };
};

/** Pure reducer from a decoded worker event to the next call snapshot. */
export const applyVoiceEvent = (
  snapshot: VoiceCallSnapshot,
  event: VoiceServerEvent,
): VoiceCallSnapshot => {
  if (event.type === "session.closed") return applyClosedEvent(snapshot, event);
  if (!snapshot.isActive) return snapshot;

  switch (event.type) {
    case "session.state": {
      const state = mapSessionState(event.state);
      if (!state) return snapshot;
      const escalation =
        state === "transferred" && snapshot.escalation
          ? { ...snapshot.escalation, phase: "transferred" as const }
          : snapshot.escalation;
      return state !== snapshot.state || escalation !== snapshot.escalation
        ? { ...snapshot, state, escalation }
        : snapshot;
    }
    case "transcript.final":
      return appendTranscript(snapshot, event);
    case "agent.state":
      return {
        ...snapshot,
        activeAgent: event.agent,
        state:
          event.reason === "session_start" && snapshot.state === "connecting"
            ? "listening"
            : snapshot.state,
      };
    case "handover.started":
      return {
        ...snapshot,
        handover: {
          requestId: event.requestId,
          phase: "started",
          from: event.from,
          to: event.to,
          reason: event.reason,
        },
      };
    case "handover.completed": {
      const handover: VoiceHandoverState = {
        requestId: event.requestId,
        phase: "completed",
        from: event.from,
        to: event.to,
      };
      const createdAt = toCreatedAt(event.timestamp);
      return {
        ...snapshot,
        activeAgent: event.to,
        handover,
        turns: [
          ...snapshot.turns,
          {
            id: nextTurnId(snapshot.turns, "handover"),
            speaker: "agent",
            text: "",
            handover,
            ...(createdAt ? { createdAt } : {}),
          },
        ],
      };
    }
    case "handover.failed":
      return {
        ...snapshot,
        handover: {
          requestId: event.requestId,
          phase: "failed",
          from: event.from,
          to: event.to,
          code: event.code,
          message: event.message,
        },
      };
    case "handover.expired":
      return {
        ...snapshot,
        handover: {
          requestId: event.requestId,
          phase: "expired",
          from: event.from,
          to: event.to,
        },
      };
    case "handover.reask":
      return {
        ...snapshot,
        handover: {
          requestId: event.requestId,
          phase: "reask",
          from: event.from,
          to: event.to,
          attempt: event.attempt,
          question: event.question,
        },
      };
    case "consent.state":
      return {
        ...snapshot,
        consents: {
          ...snapshot.consents,
          [event.purpose]: { decision: event.decision, method: event.method },
        },
      };
    case "transcript.interim":
      return appendCallerInterim(snapshot, event);
    case "tool.call":
      return appendToolCall(snapshot, event.tool, event.turnId, event.timestamp);
    case "skill.call":
      return appendSkillCall(snapshot, event.skill, event.turnId, event.timestamp);
    case "noise_cancellation.state":
      return { ...snapshot, noiseFilterStatus: event.status };
    case "timing": {
      if (event.stage === "connection") {
        return {
          ...snapshot,
          connectionTiming: event.voiceConnectionTiming ?? snapshot.connectionTiming,
          noiseFilterStatus: event.noiseFilterStatus ?? snapshot.noiseFilterStatus,
        };
      }
      if (event.stage === "session") {
        return {
          ...snapshot,
          sessionDurationMs: event.durationMs ?? snapshot.sessionDurationMs,
        };
      }
      return appendLatency(snapshot, event);
    }
    case "escalation.dialing":
      return {
        ...snapshot,
        escalation: toEscalationState("dialing", event, event.fallback),
      };
    case "escalation.simulated":
      return {
        ...snapshot,
        escalation: toEscalationState("simulated", event, false, event.fallbackChain),
      };
    case "escalation.connected":
      return {
        ...snapshot,
        escalation: toEscalationState("connected", event, event.fallback),
      };
    case "escalation.ended":
      return {
        ...snapshot,
        escalation: snapshot.escalation
          ? { ...snapshot.escalation, phase: "ended" }
          : toEscalationState("ended", event),
      };
    case "escalation.failed":
      return {
        ...snapshot,
        escalation: toEscalationState("failed", event, event.fallback),
      };
    case "escalation.declined":
      return {
        ...snapshot,
        escalation: toEscalationState("declined", event, event.fallback),
      };
    case "error":
      return {
        ...snapshot,
        error: { code: event.code, message: event.message, retryable: event.retryable === true },
      };
    default:
      return snapshot;
  }
};
