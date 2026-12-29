import { toVoiceHistoryOverview } from "./voice-history-overview.util";
import type {
  VoiceHistoryConversation,
  VoiceHistoryItem,
  VoiceHistoryMessageRow,
  VoiceHistoryMode,
  VoiceHistorySession,
  VoiceHistoryViewModel,
} from "./voice-history.type";

const TRANSCRIPT_KEY = "ui_transcript";
const TIMING_KEY = "voice_turn_timing";
const HANDOVER_KEY = "voice_handover";
const HANDOFF_KEY = "human_handoff";
const SPEAKER_KEY = "voice_speaker";
const HANDOFF_TRANSCRIPT_KEY = "voice_handoff_transcript";
const AGENT_KEY = "agent";
const TURN_ID_KEY = "voice_turn_id";
const TOOL_CALLS_KEY = "tool_calls";
const FRAMES_KEY = "frames";
const TOOL_CALL_ID_KEY = "tool_call_id";
const HISTORY_KEY = "voice_history";
const KB_CONTEXT_OPEN = "[Knowledge Base Context]";
const KB_CONTEXT_CLOSE = "[/Knowledge Base Context]";

const stripKnowledgeBaseContext = (content: string): string => {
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

const toCallerText = stripKnowledgeBaseContext;

const toTime = (value: string): number => new Date(value).getTime();

const toMode = (value: unknown): VoiceHistoryMode =>
  value === "test" || value === "live" || value === "not_recorded" ? value : "not_recorded";

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

const isHumanUtterance = (metadata: Record<string, unknown> | null): boolean => {
  if (metadata?.[SPEAKER_KEY] === "human") return true;
  const handoff = metadata?.[HANDOFF_TRANSCRIPT_KEY];
  return isRecord(handoff) && handoff.speaker === "human";
};

const toNumber = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;

const toElapsedMs = (createdAt: string, startAt: string): number => {
  const start = new Date(startAt).getTime();
  const current = new Date(createdAt).getTime();
  if (!Number.isFinite(start) || !Number.isFinite(current)) return 0;
  return Math.max(0, current - start);
};

const toAgentRole = (value: unknown): "primary" | "manager" | undefined => {
  if (typeof value !== "string") return undefined;
  const role = value.toLowerCase();
  return role === "primary" || role === "manager" ? role : undefined;
};

const toAgentIdentity = (value: unknown) => {
  if (!isRecord(value)) return undefined;
  const { id, name, versionId, role, depth } = value;
  const normalizedRole = toAgentRole(role);
  if (typeof id !== "string" || !normalizedRole || typeof depth !== "number") return undefined;
  return {
    id,
    name: typeof name === "string" ? name : "",
    versionId: typeof versionId === "string" ? versionId : "",
    role: normalizedRole,
    depth,
  };
};

const toLatency = (metadata: Record<string, unknown> | null | undefined) => {
  const timing = metadata?.[TIMING_KEY];
  if (!isRecord(timing)) return undefined;
  return {
    speechToTextMs: toNumber(timing.stt_ms),
    endpointingMs: toNumber(timing.endpointing_ms),
    firstTokenMs: toNumber(timing.llm_first_token_ms),
    firstAudioMs: toNumber(timing.tts_first_audio_ms),
    callerToSpeakingMs: toNumber(timing.caller_to_speaking_ms),
    ttftMs: toNumber(timing.ttft_ms),
    durationMs: toNumber(timing.duration_ms),
  };
};

const readHistory = (
  metadata: Record<string, unknown> | null | undefined,
): Record<string, unknown> | null => {
  const history = metadata?.[HISTORY_KEY];
  return isRecord(history) ? history : null;
};

type ToolEntry = {
  callId: string;
  name: string;
  args?: Record<string, unknown> | null;
  content?: string;
  status?: string | null;
  durationMs?: number | null;
  turnId?: number | null;
  agent?: ReturnType<typeof toAgentIdentity>;
  createdAt: string;
};

export const normalizeVoiceHistory = (
  conversation: VoiceHistoryConversation,
  session: VoiceHistorySession | null,
  messages: VoiceHistoryMessageRow[],
): VoiceHistoryViewModel => {
  const startAt = conversation.createdOn;
  const sorted = [...messages].sort((a, b) => {
    const aTime = toTime(a.createdOn);
    const bTime = toTime(b.createdOn);
    if (!Number.isFinite(aTime) && !Number.isFinite(bTime)) return 0;
    if (!Number.isFinite(aTime)) return 1;
    if (!Number.isFinite(bTime)) return -1;
    return aTime - bTime;
  });
  const items: VoiceHistoryItem[] = [];
  const tools = new Map<string, ToolEntry>();
  const toolOrder: string[] = [];
  const handoverSeen = new Set<string>();

  const ensureTool = (callId: string, createdAt: string, fallbackName = "Tool"): ToolEntry => {
    const existing = tools.get(callId);
    if (existing) {
      const currentTime = toTime(existing.createdAt);
      const incomingTime = toTime(createdAt);
      if (
        Number.isFinite(incomingTime) &&
        (!Number.isFinite(currentTime) || incomingTime < currentTime)
      ) {
        existing.createdAt = createdAt;
      }
      return existing;
    }
    const entry: ToolEntry = {
      callId,
      name: fallbackName,
      createdAt,
    };
    tools.set(callId, entry);
    toolOrder.push(callId);
    return entry;
  };

  for (const message of sorted) {
    const metadata = isRecord(message.metadata) ? message.metadata : null;
    if (metadata?.[TRANSCRIPT_KEY] === true) {
      const frames = metadata[FRAMES_KEY];
      if (Array.isArray(frames)) {
        for (const frame of frames) {
          if (!isRecord(frame)) continue;
          if (frame.type === "tool_call" && isRecord(frame.output)) {
            const output = frame.output;
            const callId =
              typeof output.tool_call_id === "string" && output.tool_call_id
                ? output.tool_call_id
                : typeof output.callId === "string" && output.callId
                  ? output.callId
                  : null;
            if (!callId) continue;
            const entry = ensureTool(
              callId,
              message.createdOn,
              typeof output.name === "string" ? output.name : "Tool",
            );
            if (isRecord(output.args)) entry.args = output.args;
            if (typeof output.content === "string") entry.content = output.content;
            if (typeof output.status === "string") entry.status = output.status;
          }
          if (
            (frame.type === "handover" || frame.type === "handover.failed") &&
            isRecord(frame.output)
          ) {
            const phase = frame.type === "handover.failed" ? "failed" : "completed";
            const requestId =
              typeof frame.output.requestId === "string" ? frame.output.requestId : null;
            if (!requestId) continue;
            const key = `handover:${requestId}:${phase}`;
            if (handoverSeen.has(key)) continue;
            handoverSeen.add(key);
            const from = toAgentIdentity(frame.output.from);
            const to = toAgentIdentity(frame.output.to);
            items.push({
              kind: "handover",
              id: key,
              requestId,
              phase,
              fromName: from?.name ?? "Agent",
              toName: to?.name ?? "Agent",
              reason: typeof frame.output.reason === "string" ? frame.output.reason : null,
              createdAt: message.createdOn,
              elapsedMs: toElapsedMs(message.createdOn, startAt),
            });
          }
        }
      }
      continue;
    }

    if (message.role === "Tool") {
      const callId =
        typeof metadata?.[TOOL_CALL_ID_KEY] === "string"
          ? (metadata[TOOL_CALL_ID_KEY] as string)
          : null;
      const name =
        typeof metadata?.name === "string" && metadata.name ? (metadata.name as string) : "Tool";
      if (!callId) {
        items.push({
          kind: "system",
          id: `tool-unknown-${message.id}`,
          text: message.content || `Result: ${name}`,
          createdAt: message.createdOn,
          elapsedMs: toElapsedMs(message.createdOn, startAt),
        });
        continue;
      }
      const entry = ensureTool(callId, message.createdOn, name);
      entry.name = name;
      entry.content = message.content;
      if (typeof metadata?.status === "string") entry.status = metadata.status as string;
      const duration = toNumber(metadata?.duration_ms);
      if (duration !== null) entry.durationMs = duration;
      const history = readHistory(metadata);
      if (history && isRecord(history.toolArgs))
        entry.args = history.toolArgs as Record<string, unknown>;
      const turnValue = metadata?.[TURN_ID_KEY];
      if (typeof turnValue === "number") entry.turnId = turnValue;
      const agent = toAgentIdentity(metadata?.[AGENT_KEY]);
      if (agent) entry.agent = agent;
      entry.createdAt = message.createdOn;
      continue;
    }

    if (message.role === "User") {
      const text = toCallerText(message.content);
      if (!text) continue;
      const turnValue = metadata?.[TURN_ID_KEY];
      items.push({
        kind: "message",
        id: message.id,
        speaker: isHumanUtterance(metadata) ? "human" : "caller",
        text,
        createdAt: message.createdOn,
        elapsedMs: toElapsedMs(message.createdOn, startAt),
        turnId: typeof turnValue === "number" ? turnValue : null,
      });
      continue;
    }

    if (message.role === "Assistant" && metadata?.[HANDOFF_KEY] === true) {
      items.push({
        kind: "human_handoff",
        id: message.id,
        text: message.content.trim() || "A person handled this call.",
        createdAt: message.createdOn,
        elapsedMs: toElapsedMs(message.createdOn, startAt),
      });
      continue;
    }

    if (message.role === "Assistant") {
      const calls = metadata?.[TOOL_CALLS_KEY];
      if (Array.isArray(calls)) {
        for (const call of calls) {
          if (!isRecord(call)) continue;
          const callId =
            typeof call.tool_call_id === "string"
              ? call.tool_call_id
              : typeof call.id === "string"
                ? call.id
                : null;
          if (!callId) continue;
          const entry = ensureTool(
            callId,
            message.createdOn,
            typeof call.name === "string" && call.name ? call.name : "Tool",
          );
          if (isRecord(call.args)) entry.args = call.args as Record<string, unknown>;
          if (typeof call.name === "string") entry.name = call.name;
        }
      }
      const text = message.content.trim();
      if (!text) continue;
      const handoverValue = metadata?.[HANDOVER_KEY];
      if (isRecord(handoverValue) && typeof handoverValue.requestId === "string") {
        const key = `handover:${handoverValue.requestId}:completed`;
        if (!handoverSeen.has(key)) {
          handoverSeen.add(key);
          const from = toAgentIdentity(handoverValue.from);
          const to = toAgentIdentity(handoverValue.to);
          items.push({
            kind: "handover",
            id: key,
            requestId: handoverValue.requestId,
            phase: "completed",
            fromName: from?.name ?? "Agent",
            toName: to?.name ?? "Agent",
            reason: typeof handoverValue.reason === "string" ? handoverValue.reason : null,
            createdAt: message.createdOn,
            elapsedMs: toElapsedMs(message.createdOn, startAt),
          });
        }
      }
      const history = readHistory(metadata);
      items.push({
        kind: "message",
        id: message.id,
        speaker: "agent",
        text,
        createdAt: message.createdOn,
        elapsedMs: toElapsedMs(message.createdOn, startAt),
        agent: toAgentIdentity(metadata?.[AGENT_KEY]) ?? null,
        latency: toLatency(metadata) ?? null,
        interrupted: history?.interrupted === true,
        turnId:
          typeof metadata?.[TURN_ID_KEY] === "number" ? (metadata[TURN_ID_KEY] as number) : null,
      });
      continue;
    }

    const systemText = message.content.trim();
    if (!systemText) continue;
    items.push({
      kind: "system",
      id: message.id,
      text: systemText,
      createdAt: message.createdOn,
      elapsedMs: toElapsedMs(message.createdOn, startAt),
    });
  }

  for (const callId of toolOrder) {
    const entry = tools.get(callId);
    if (!entry) continue;
    const elapsed = toElapsedMs(entry.createdAt, startAt);
    items.push({
      kind: "tool_call",
      id: `tool-call:${callId}`,
      callId,
      name: entry.name,
      args: entry.args ?? null,
      status: entry.status ?? null,
      turnId: entry.turnId ?? null,
      agent: entry.agent ?? null,
      createdAt: entry.createdAt,
      elapsedMs: elapsed,
    });
    items.push({
      kind: "tool_result",
      id: `tool-result:${callId}`,
      callId,
      name: entry.name,
      output: entry.content ?? "",
      status: entry.status ?? null,
      durationMs: entry.durationMs ?? null,
      createdAt: entry.createdAt,
      elapsedMs: elapsed,
    });
  }

  items.sort((a, b) => {
    const aTime = toTime(a.createdAt);
    const bTime = toTime(b.createdAt);
    if (!Number.isFinite(aTime) && !Number.isFinite(bTime)) return 0;
    if (!Number.isFinite(aTime)) return 1;
    if (!Number.isFinite(bTime)) return -1;
    const time = aTime - bTime;
    if (time !== 0) return time;
    const order = (item: VoiceHistoryItem): number =>
      item.kind === "tool_call"
        ? 0
        : item.kind === "tool_result"
          ? 1
          : item.kind === "handover"
            ? 2
            : item.kind === "human_handoff"
              ? 3
              : item.kind === "message"
                ? 4
                : 5;
    return order(a) - order(b);
  });

  const events = items.map((item) => {
    if (item.kind === "message") {
      const isAgent = item.speaker === "agent";
      return {
        id: `event-${item.id}`,
        kind: "message" as const,
        title: isAgent
          ? "Agent reply"
          : item.speaker === "human"
            ? "Human message"
            : "Caller message",
        description: isAgent
          ? `Role: assistant${item.interrupted ? " · interrupted" : ""}`
          : item.speaker === "human"
            ? "Human executive spoke"
            : "Caller spoke",
        elapsedMs: item.elapsedMs,
        createdAt: item.createdAt,
        correlationId: item.id,
      };
    }
    if (item.kind === "tool_call") {
      return {
        id: `event-${item.id}`,
        kind: "tool_call" as const,
        title: `Tool call: ${item.name}`,
        description: `Tool call ${item.callId}`,
        elapsedMs: item.elapsedMs,
        createdAt: item.createdAt,
        correlationId: item.id,
      };
    }
    if (item.kind === "tool_result") {
      return {
        id: `event-${item.id}`,
        kind: "tool_result" as const,
        title: `Result: ${item.name}`,
        description: item.status ? `Status: ${item.status}` : "Tool result recorded",
        elapsedMs: item.elapsedMs,
        createdAt: item.createdAt,
        correlationId: item.id,
      };
    }
    if (item.kind === "handover") {
      return {
        id: `event-${item.id}`,
        kind: "handover" as const,
        title: `Handover ${item.fromName} → ${item.toName}`,
        description: `Phase: ${item.phase}`,
        elapsedMs: item.elapsedMs,
        createdAt: item.createdAt,
        correlationId: item.id,
      };
    }
    if (item.kind === "human_handoff") {
      return {
        id: `event-${item.id}`,
        kind: "human_handoff" as const,
        title: "Human handoff",
        description: item.text.slice(0, 120),
        elapsedMs: item.elapsedMs,
        createdAt: item.createdAt,
        correlationId: item.id,
      };
    }
    return {
      id: `event-${item.id}`,
      kind: "system" as const,
      title: "System note",
      description: item.text.slice(0, 120),
      elapsedMs: item.elapsedMs,
      createdAt: item.createdAt,
      correlationId: item.id,
    };
  });

  const startedEvent = {
    id: "event-session-started",
    kind: "session" as const,
    title: "Session started",
    description: `Channel voice · ${toMode(session?.mode)}`,
    elapsedMs: 0,
    createdAt: startAt,
    correlationId: "session-started",
  };
  const endAt = conversation.end?.endedAt ?? conversation.lastModifiedOn ?? startAt;
  const durationMs = toElapsedMs(endAt, startAt);
  const statusLabel =
    (conversation.status ?? "").toLowerCase() === "completed"
      ? "Completed"
      : (conversation.status ?? "").toLowerCase() === "failed"
        ? "Failed"
        : "In progress";
  const endedEvent = {
    id: "event-session-ended",
    kind: "session" as const,
    title: `Session ${statusLabel.toLowerCase()}`,
    description: `Status: ${statusLabel}`,
    elapsedMs: durationMs,
    createdAt: endAt,
    correlationId: "session-ended",
  };

  const allEvents = [startedEvent, ...events, endedEvent];
  const userTurns = items.filter(
    (item) => item.kind === "message" && (item.speaker === "caller" || item.speaker === "human"),
  ).length;
  const toolCalls = toolOrder.length;
  const handovers = items.filter((item) => item.kind === "handover").length;

  return {
    items,
    events: allEvents,
    overview: toVoiceHistoryOverview(conversation, session, sorted, items, durationMs),
    stats: {
      messages: items.filter((item) => item.kind === "message").length,
      userTurns,
      toolCalls,
      handovers,
      durationMs,
    },
    isEmpty: items.length === 0,
    isLegacy: session === null,
    isReconstructed: session === null && items.length > 0,
  };
};

export const formatVoiceHistoryElapsed = (ms: number): string => {
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
};

export const formatVoiceHistoryMessageTime = (iso: string, now = new Date()): string => {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "-";
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();
  return date.toLocaleString(undefined, {
    ...(sameDay
      ? {}
      : {
          month: "short",
          day: "numeric",
          ...(date.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }),
        }),
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  });
};

export const formatVoiceHistoryDateTime = (iso: string): string => {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "-";
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "medium" });
};
