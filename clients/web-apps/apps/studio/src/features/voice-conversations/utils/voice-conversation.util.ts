import type { VoiceCaptionTurn, VoiceToolCall, VoiceTurnLatency } from "@avplatform/assistant-chat";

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
const KB_CONTEXT_PATTERN = /\[Knowledge Base Context\][\s\S]*?\[\/Knowledge Base Context\]\s*/g;

// IMPORTANT NOTE: pipeline calls saved the KB block as the caller message, so
// calls recorded before the persistence fix still carry it in their rows. The
// markers are duplicated from the backend kb_context_markers module.
const toCallerText = (content: string): string => content.replace(KB_CONTEXT_PATTERN, "").trim();

const toNumber = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;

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
  };
  return Object.values(latency).some((ms) => ms !== null) ? latency : undefined;
};

const toOutcome = (status: ConversationStatusEnum): VoiceConversationOutcome => {
  if (status === ConversationStatusEnum.Failed) return "error";
  if (status === ConversationStatusEnum.Active) return "active";
  return "completed";
};

const toToolCall = (message: ConversationMessageDto): VoiceToolCall => {
  const name = message.metadata?.name;
  const durationMs = toNumber(message.metadata?.duration_ms);
  return {
    name: typeof name === "string" && name ? name : "Tool",
    ...(durationMs !== null ? { durationMs } : {}),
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

    // IMPORTANT NOTE: pipeline turns store a UI-only transcript row with the same
    // text; only its timing is used, never its content.
    if (message.metadata?.[TRANSCRIPT_KEY] === true) {
      if (latency) turns = attachLatency(turns, latency);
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
      turns.push({ id: message.id, speaker: "caller", text, createdAt: message.createdOn });
    } else if (message.role === ConversationMessageSenderEnum.Assistant) {
      const toolCalls = pendingToolCalls;
      pendingToolCalls = [];
      pendingToolCreatedAt = undefined;
      turns.push({
        id: message.id,
        speaker: "agent",
        text,
        createdAt: message.createdOn,
        latency,
        ...(toolCalls.length ? { toolCalls } : {}),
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
