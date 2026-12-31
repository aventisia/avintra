import type {
  VoiceAgentIdentity,
  VoiceCaptionTurn,
  VoiceHandoverState,
  VoiceToolCall,
  VoiceTurnLatency,
} from "@avplatform/assistant-chat";

import type { ConversationDto, ConversationMessageDto } from "../dtos/conversation.dto";
import { ConversationMessageSenderEnum } from "../enums/conversation-message-sender.enum";
import { ConversationStatusEnum } from "../enums/conversation-status.enum";
import type {
  VoiceConversationDay,
  VoiceConversationOutcome,
  VoiceConversationSummary,
} from "../types/voice-conversation.type";

const TRANSCRIPT_KEY = "ui_transcript";
const TIMING_KEY = "voice_turn_timing";
const HANDOVER_KEY = "voice_handover";
const SPEAKER_KEY = "voice_speaker";
const HANDOFF_TRANSCRIPT_KEY = "voice_handoff_transcript";
const AGENT_KEY = "agent";
const KB_CONTEXT_OPEN = "[Knowledge Base Context]";
const KB_CONTEXT_CLOSE = "[/Knowledge Base Context]";

// IMPORTANT NOTE: pipeline calls saved the KB block as the caller message, so
// calls recorded before the persistence fix still carry it in their rows. The
// markers are duplicated from the backend kb_context_markers module.
const toCallerText = (content: string): string => {
  let result = "";
  let cursor = 0;

  while (cursor < content.length) {
    const start = content.indexOf(KB_CONTEXT_OPEN, cursor);
    if (start === -1) break;
    const end = content.indexOf(KB_CONTEXT_CLOSE, start + KB_CONTEXT_OPEN.length);
    if (end === -1) break;

    result += content.slice(cursor, start);
    cursor = end + KB_CONTEXT_CLOSE.length;
    while (cursor < content.length && content.charAt(cursor).trim() === "") cursor += 1;
  }

  return (result + content.slice(cursor)).trim();
};

const toNumber = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

const toAgentRole = (value: unknown): VoiceAgentIdentity["role"] | undefined => {
  if (typeof value !== "string") return undefined;
  const role = value.toLowerCase();
  return role === "primary" || role === "manager" ? role : undefined;
};

const toAgentIdentity = (value: unknown): VoiceAgentIdentity | undefined => {
  if (!isRecord(value)) return undefined;
  const { id, name, versionId, role, depth } = value;
  const normalizedRole = toAgentRole(role);
  if (typeof id !== "string" || !normalizedRole || typeof depth !== "number") {
    return undefined;
  }
  return {
    id,
    name: typeof name === "string" ? name : "",
    versionId: typeof versionId === "string" ? versionId : "",
    role: normalizedRole,
    depth,
  };
};

const toHandoverState = (
  value: unknown,
  phase: VoiceHandoverState["phase"] = "completed",
): VoiceHandoverState | undefined => {
  if (!isRecord(value)) return undefined;
  const requestId = value.requestId;
  const from = toAgentIdentity(value.from);
  const to = toAgentIdentity(value.to);
  if (typeof requestId !== "string" || !from || !to) return undefined;
  return {
    requestId,
    phase,
    from,
    to,
    ...(typeof value.reason === "string" ? { reason: value.reason } : {}),
  };
};

const handoverFromFrames = (frames: unknown): VoiceHandoverState | undefined => {
  if (!Array.isArray(frames)) return undefined;
  for (const frame of frames) {
    if (!isRecord(frame)) continue;
    if (frame.type !== "handover" && frame.type !== "handover.failed") continue;
    const state = toHandoverState(
      frame.output,
      frame.type === "handover.failed" ? "failed" : "completed",
    );
    if (state) return state;
  }
  return undefined;
};

const toBoolean = (value: unknown): boolean | null => (typeof value === "boolean" ? value : null);

const toOptionalString = (value: unknown): string | undefined =>
  typeof value === "string" && value ? value : undefined;

const toLatency = (
  metadata: Record<string, unknown> | null | undefined,
): VoiceTurnLatency | undefined => {
  const timing = metadata?.[TIMING_KEY];
  if (!timing || typeof timing !== "object") return undefined;

  const value = timing as Record<string, unknown>;
  const latency: VoiceTurnLatency = {
    speechToTextMs: toNumber(value.stt_ms),
    endpointingMs: toNumber(value.endpointing_ms),
    firstTokenMs: toNumber(value.llm_first_token_ms),
    firstAudioMs: toNumber(value.tts_first_audio_ms),
    callerToSpeakingMs: toNumber(value.caller_to_speaking_ms),
    ttftMs: toNumber(value.ttft_ms),
    durationMs: toNumber(value.duration_ms),
    ...(toOptionalString(value.engine) !== undefined
      ? { engine: toOptionalString(value.engine) }
      : {}),
    ...(toOptionalString(value.turn_kind) !== undefined
      ? { turnKind: toOptionalString(value.turn_kind) }
      : {}),
    ...(value.turn_index === undefined ? {} : { turnIndex: toNumber(value.turn_index) }),
    ...(value.first_delta_ms === undefined ? {} : { firstDeltaMs: toNumber(value.first_delta_ms) }),
    ...(value.t1_vad_end_ms === undefined ? {} : { t1VadEndMs: toNumber(value.t1_vad_end_ms) }),
    ...(value.t2_eot_ms === undefined ? {} : { t2EotMs: toNumber(value.t2_eot_ms) }),
    ...(value.t3_stt_final_ms === undefined
      ? {}
      : { t3SttFinalMs: toNumber(value.t3_stt_final_ms) }),
    ...(value.t4_llm_start_ms === undefined
      ? {}
      : { t4LlmStartMs: toNumber(value.t4_llm_start_ms) }),
    ...(value.t5_first_token_ms === undefined
      ? {}
      : { t5FirstTokenMs: toNumber(value.t5_first_token_ms) }),
    ...(value.t6_tts_start_ms === undefined
      ? {}
      : { t6TtsStartMs: toNumber(value.t6_tts_start_ms) }),
    ...(value.t7_first_tts_frame_ms === undefined
      ? {}
      : { t7FirstTtsFrameMs: toNumber(value.t7_first_tts_frame_ms) }),
    ...(value.t8_first_publish_ms === undefined
      ? {}
      : { t8FirstPublishMs: toNumber(value.t8_first_publish_ms) }),
    ...(value.tts_streamed === undefined ? {} : { ttsStreamed: toBoolean(value.tts_streamed) }),
  };
  return Object.values(latency).some(
    (entry) => entry !== null && entry !== undefined && entry !== "",
  )
    ? latency
    : undefined;
};

const toOutcome = (status: ConversationStatusEnum): VoiceConversationOutcome => {
  if (status === ConversationStatusEnum.Failed) return "error";
  if (status === ConversationStatusEnum.Active) return "active";
  return "completed";
};

const toToolCall = (message: ConversationMessageDto): VoiceToolCall => {
  const name = message.metadata?.name;
  const durationMs = toNumber(message.metadata?.duration_ms);
  const status = message.metadata?.status;
  return {
    name: typeof name === "string" && name ? name : "Tool",
    ...(durationMs !== null ? { durationMs } : {}),
    ...(typeof status === "string" && status ? { status } : {}),
  };
};

const toDurationMs = (startedAt: string, endedAt: string): number => {
  const started = new Date(startedAt).getTime();
  const ended = new Date(endedAt).getTime();
  return Number.isFinite(started) && Number.isFinite(ended) ? Math.max(0, ended - started) : 0;
};

export const toVoiceConversationSummary = (dto: ConversationDto): VoiceConversationSummary => ({
  id: dto.id,
  title: dto.title,
  startedAt: dto.createdOn,
  durationMs: toDurationMs(dto.createdOn, dto.lastModifiedOn),
  outcome: toOutcome(dto.status),
});

const attachLatency = (
  turns: VoiceCaptionTurn[],
  latency: VoiceTurnLatency,
): VoiceCaptionTurn[] => {
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    if (turns[index].speaker !== "agent") continue;
    return turns.map((turn, position) => (position === index ? { ...turn, latency } : turn));
  }
  return turns;
};

export const toVoiceConversationTurns = (
  messages: ConversationMessageDto[],
): VoiceCaptionTurn[] => {
  let turns: VoiceCaptionTurn[] = [];
  let pendingToolCalls: VoiceToolCall[] = [];
  let pendingToolCreatedAt: string | undefined;

  for (const message of messages) {
    const latency = toLatency(message.metadata);
    const agent = toAgentIdentity(message.metadata?.[AGENT_KEY]);

    // IMPORTANT NOTE: pipeline turns store a UI-only transcript row with the same
    // text; only its timing and handover frame are used, never its content.
    if (message.metadata?.[TRANSCRIPT_KEY] === true) {
      if (latency) turns = attachLatency(turns, latency);
      const handover = handoverFromFrames(message.metadata?.frames);
      if (handover) {
        turns.push({
          id: `handover-${message.id}`,
          speaker: "agent",
          text: "",
          createdAt: message.createdOn,
          handover,
        });
      }
      continue;
    }

    if (message.role === ConversationMessageSenderEnum.Tool) {
      pendingToolCalls.push(toToolCall(message));
      pendingToolCreatedAt = message.createdOn;
      continue;
    }

    const text =
      message.role === ConversationMessageSenderEnum.User
        ? toCallerText(message.content)
        : message.content.trim();
    if (!text) continue;
    if (message.role === ConversationMessageSenderEnum.User) {
      const handoff = message.metadata?.[HANDOFF_TRANSCRIPT_KEY];
      const isHuman =
        message.metadata?.[SPEAKER_KEY] === "human" ||
        (isRecord(handoff) && handoff.speaker === "human");
      turns.push({
        id: message.id,
        speaker: isHuman ? "human" : "caller",
        text,
        createdAt: message.createdOn,
      });
    } else if (message.role === ConversationMessageSenderEnum.Assistant) {
      const toolCalls = pendingToolCalls;
      pendingToolCalls = [];
      pendingToolCreatedAt = undefined;
      const handover = toHandoverState(message.metadata?.[HANDOVER_KEY]);
      turns.push({
        id: message.id,
        speaker: "agent",
        text,
        createdAt: message.createdOn,
        latency,
        ...(toolCalls.length ? { toolCalls } : {}),
        ...(agent ? { agent } : {}),
        ...(handover ? { handover } : {}),
      });
    }
  }

  if (pendingToolCalls.length) {
    turns.push({
      id: "tool-calls",
      speaker: "agent",
      text: "",
      createdAt: pendingToolCreatedAt,
      toolCalls: pendingToolCalls,
    });
  }

  return turns;
};

/** The turn being spoken at `seconds` into the recording, matched by each turn's stored time. */
export const toActiveTurnId = (
  turns: VoiceCaptionTurn[],
  recordingStartedAt: string | undefined,
  seconds: number,
): string | undefined => {
  if (!recordingStartedAt || seconds <= 0) return undefined;
  const startedAt = new Date(recordingStartedAt).getTime();
  if (Number.isNaN(startedAt)) return undefined;

  let activeId: string | undefined;
  for (const turn of turns) {
    if (!turn.createdAt) continue;
    const offset = (new Date(turn.createdAt).getTime() - startedAt) / 1000;
    if (!Number.isFinite(offset) || offset < 0 || offset > seconds) continue;
    activeId = turn.id;
  }
  return activeId;
};

/** Groups calls into days, newest day and newest call first; calls without a valid start time are left out. */
export const groupConversationsByDay = (
  conversations: VoiceConversationSummary[],
): VoiceConversationDay[] => {
  const days = new Map<string, VoiceConversationDay>();
  const timed = conversations
    .map((conversation) => ({
      conversation,
      startedAt: new Date(conversation.startedAt).getTime(),
    }))
    .filter(({ startedAt }) => !Number.isNaN(startedAt))
    .sort((a, b) => b.startedAt - a.startedAt);

  timed.forEach(({ conversation, startedAt }) => {
    const date = new Date(startedAt).toDateString();
    const day = days.get(date) ?? { date, startedAt, entries: [] };
    day.entries.push(conversation);
    days.set(date, day);
  });

  return Array.from(days.values());
};
