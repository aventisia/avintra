import type { VoiceHistoryConfigSection } from "./voice-history-config.util";
import type {
  VoiceHistoryAnalysis,
  VoiceHistoryConversation,
  VoiceHistoryItem,
  VoiceHistoryMessageRow,
  VoiceHistoryOverview,
  VoiceHistorySession,
  VoiceHistoryTokens,
  VoiceHistoryToolSummary,
} from "./voice-history.type";

const NOT_RECORDED = "Not recorded";

const END_REASON_LABELS: Record<string, string> = {
  participant_disconnected: "Caller hung up",
  agent_ended_call: "Agent ended the call",
  max_duration: "Time limit reached",
  error: "Error",
  connection_lost: "Connection lost",
};

const CHANNEL_LABELS: Record<string, string> = {
  Studio: "Browser",
  PhoneInbound: "Phone (inbound)",
  PhoneOutbound: "Phone (outbound)",
  Widget: "Website widget",
};

const MODE_LABELS = { test: "Test", live: "Live", not_recorded: NOT_RECORDED };

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

const toCount = (value: unknown): number =>
  typeof value === "number" && Number.isFinite(value) && value > 0 ? value : 0;

const average = (values: number[]): number | null =>
  values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;

const median = (values: number[]): number | null => {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
};

export const isVoiceToolError = (status: string | null | undefined) =>
  typeof status === "string" && /error|fail/i.test(status);

const toReplyTimes = (rows: VoiceHistoryMessageRow[]): number[] =>
  rows.flatMap((row) => {
    const timing = row.metadata?.voice_turn_timing;
    if (!isRecord(timing) || timing.turn_kind === "intro" || timing.reference !== "speech_end")
      return [];
    const replyMs = timing.caller_to_speaking_ms;
    return typeof replyMs === "number" && Number.isFinite(replyMs) && replyMs >= 0 ? [replyMs] : [];
  });

const toTokens = (
  rows: VoiceHistoryMessageRow[],
  realtime: VoiceHistoryTokens | null | undefined,
): VoiceHistoryTokens | null => {
  let inputTokens = toCount(realtime?.inputTokens);
  let outputTokens = toCount(realtime?.outputTokens);
  let isPartial = realtime?.isPartial === true;

  for (const row of rows) {
    const metadata = row.metadata;
    if (row.role !== "Assistant" || metadata?.ui_transcript === true) continue;
    const usage = metadata?.usage_metadata;
    if (isRecord(usage)) {
      inputTokens += toCount(usage.input_tokens);
      outputTokens += toCount(usage.output_tokens);
      continue;
    }
    const isScripted =
      metadata?.voice_turn_id === 0 ||
      metadata?.human_handoff === true ||
      isRecord(metadata?.pending_handover);
    if (isScripted || !row.content.trim()) continue;
    if (metadata?.voice_engine !== "realtime" || !realtime) isPartial = true;
  }

  return inputTokens || outputTokens ? { inputTokens, outputTokens, isPartial } : null;
};

const toTools = (items: VoiceHistoryItem[]): VoiceHistoryToolSummary[] => {
  const tools = new Map<
    string,
    { firstItemId: string; statuses: unknown[]; durations: number[] }
  >();
  const nameByCallId = new Map<string, string>();
  for (const item of items) {
    if (item.kind === "tool_call") {
      nameByCallId.set(item.callId, item.name);
      const tool = tools.get(item.name) ?? { firstItemId: item.id, statuses: [], durations: [] };
      tool.statuses.push(item.status);
      tools.set(item.name, tool);
    }
    if (item.kind === "tool_result" && item.durationMs != null)
      tools.get(nameByCallId.get(item.callId) ?? "")?.durations.push(item.durationMs);
  }
  return Array.from(tools, ([name, tool]) => ({
    name,
    firstItemId: tool.firstItemId,
    runs: tool.statuses.length,
    failures: tool.statuses.filter((status) => isVoiceToolError(status as string | null)).length,
    averageMs: average(tool.durations),
  }));
};

/** Derives the call's Overview figures from its stored rows and normalized transcript. */
export const toVoiceHistoryOverview = (
  conversation: VoiceHistoryConversation,
  session: VoiceHistorySession | null,
  rows: VoiceHistoryMessageRow[],
  items: VoiceHistoryItem[],
  durationMs: number,
): VoiceHistoryOverview => {
  const messages = items.filter((item) => item.kind === "message");
  const replyTimes = toReplyTimes(rows);
  const isOutsideStudio = Boolean(
    conversation.voiceSource && conversation.voiceSource !== "Studio",
  );

  return {
    startedAt: conversation.createdOn,
    durationMs,
    isInProgress: (conversation.status ?? "").toLowerCase() === "active",
    endReason: conversation.end?.reason ?? null,
    voiceSource: conversation.voiceSource ?? null,
    mode: isOutsideStudio ? "live" : (session?.mode ?? "not_recorded"),
    typicalReplyMs: median(replyTimes),
    slowestReplyMs: replyTimes.length ? Math.max(...replyTimes) : null,
    callerMessages: messages.filter((item) => item.speaker === "caller").length,
    agentMessages: messages.filter((item) => item.speaker === "agent").length,
    humanMessages: messages.filter((item) => item.speaker === "human").length,
    interruptions: messages.filter((item) => item.interrupted).length,
    analysis: conversation.analysis ?? null,
    tokens: toTokens(rows, conversation.end?.usage),
    tools: toTools(items),
    handovers: items.flatMap((item) =>
      item.kind === "handover" && item.phase === "completed"
        ? [{ id: item.id, fromName: item.fromName, toName: item.toName }]
        : [],
    ),
    hasHumanTakeover: items.some(
      (item) =>
        item.kind === "human_handoff" || (item.kind === "message" && item.speaker === "human"),
    ),
  };
};

const VOICE_CALL_SETTLE_MS = 120_000;

/** Whether a finished call may still gain its end details, last messages, recording, or analysis. */
export const isVoiceCallSettling = (
  lastModifiedOn: string | null | undefined,
  analysis?: VoiceHistoryAnalysis | null,
): boolean =>
  analysis?.status === "pending" ||
  (Boolean(lastModifiedOn) &&
    Math.abs(Date.now() - new Date(lastModifiedOn as string).getTime()) < VOICE_CALL_SETTLE_MS);

export const formatVoiceHistoryDuration = (ms: number): string => {
  const totalSeconds = Math.round(ms / 1000);
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, "0")}`;
};

export const formatVoiceHistorySeconds = (ms: number | null): string =>
  ms === null ? NOT_RECORDED : `${(ms / 1000).toFixed(1)}s`;

const formatEndReason = ({ isInProgress, endReason }: VoiceHistoryOverview): string => {
  if (isInProgress) return "In progress";
  if (!endReason) return NOT_RECORDED;
  return END_REASON_LABELS[endReason] ?? "Ended";
};

const formatTokens = (count: number | undefined): string =>
  count === undefined ? NOT_RECORDED : count.toLocaleString();

/** Lays the Overview figures out as label and value rows; tools are rendered separately. */
export const formatVoiceHistoryOverview = (
  overview: VoiceHistoryOverview,
  callRows: { label: string; value: string }[] = [],
): VoiceHistoryConfigSection[] => {
  const { tokens, handovers } = overview;
  const startedAt = new Date(overview.startedAt);
  return [
    {
      title: "Call",
      rows: [
        {
          label: "Started",
          value: Number.isNaN(startedAt.getTime())
            ? NOT_RECORDED
            : startedAt.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }),
        },
        { label: "Duration", value: formatVoiceHistoryDuration(overview.durationMs) },
        { label: "End reason", value: formatEndReason(overview) },
        { label: "Channel", value: CHANNEL_LABELS[overview.voiceSource ?? ""] ?? NOT_RECORDED },
        { label: "Mode", value: MODE_LABELS[overview.mode] },
        ...callRows,
      ],
    },
    {
      title: "Performance",
      rows: [
        { label: "Typical reply", value: formatVoiceHistorySeconds(overview.typicalReplyMs) },
        { label: "Slowest reply", value: formatVoiceHistorySeconds(overview.slowestReplyMs) },
        { label: "Caller messages", value: String(overview.callerMessages) },
        { label: "Agent messages", value: String(overview.agentMessages) },
        ...(overview.humanMessages
          ? [{ label: "Person messages", value: String(overview.humanMessages) }]
          : []),
        { label: "Interruptions", value: String(overview.interruptions) },
      ],
    },
    {
      title: tokens?.isPartial ? "Usage (partial)" : "Usage",
      rows: [
        { label: "Input tokens", value: formatTokens(tokens?.inputTokens) },
        { label: "Output tokens", value: formatTokens(tokens?.outputTokens) },
        {
          label: "Total tokens",
          value: formatTokens(tokens ? tokens.inputTokens + tokens.outputTokens : undefined),
        },
      ],
    },
    {
      title: "Handovers",
      rows: [
        {
          label: "Between agents",
          value: handovers.length
            ? handovers.map(({ fromName, toName }) => `${fromName} → ${toName}`).join(", ")
            : "None",
        },
        { label: "To a person", value: overview.hasHumanTakeover ? "Yes" : "No" },
      ],
    },
  ];
};
