import { describe, expect, it, vi } from "vitest";

import { normalizeVoiceHistory } from "./voice-history-adapter.util";
import { formatVoiceHistoryOverview, isVoiceCallSettling } from "./voice-history-overview.util";
import type { VoiceHistoryConversation, VoiceHistoryMessageRow } from "./voice-history.type";

const at = (seconds: number) => new Date(Date.UTC(2026, 11, 9, 10, 0, seconds)).toISOString();

const conversation: VoiceHistoryConversation = {
  id: "conv-1",
  status: "Completed",
  createdOn: at(0),
  lastModifiedOn: at(40),
};

const reply = (
  id: string,
  seconds: number,
  metadata: Record<string, unknown> = {},
): VoiceHistoryMessageRow => ({
  id,
  role: "Assistant",
  content: `reply ${id}`,
  createdOn: at(seconds),
  metadata,
});

const timing = (caller_to_speaking_ms: number, extra: Record<string, unknown> = {}) => ({
  voice_turn_timing: {
    turn_kind: "reply",
    reference: "speech_end",
    caller_to_speaking_ms,
    ...extra,
  },
});

const overviewOf = (
  rows: VoiceHistoryMessageRow[],
  extra: Partial<VoiceHistoryConversation> = {},
) => normalizeVoiceHistory({ ...conversation, ...extra }, null, rows).overview;

const valueOf = (
  label: string,
  rows: VoiceHistoryMessageRow[],
  extra: Partial<VoiceHistoryConversation> = {},
) =>
  formatVoiceHistoryOverview(overviewOf(rows, extra))
    .flatMap((section) => section.rows)
    .find((row) => row.label === label)?.value;

describe("voice history overview", () => {
  it.each([
    ["participant_disconnected", "Caller hung up"],
    ["agent_ended_call", "Agent ended the call"],
    ["max_duration", "Time limit reached"],
    ["user_initiated", "Caller ended the call"],
    ["inactivity", "Ended after inactivity"],
    ["no_response", "Ended with no response"],
    ["error", "Error"],
    ["connection_lost", "Connection lost"],
    ["job_shutdown", "Ended"],
  ])("reads the end reason %s as %s", (reason, label) => {
    expect(valueOf("End reason", [], { end: { reason } })).toBe(label);
  });

  it.each([
    ["Studio", "Browser"],
    ["PhoneInbound", "Phone (inbound)"],
    ["PhoneOutbound", "Phone (outbound)"],
    ["Widget", "Website widget"],
  ])("names the %s channel %s", (voiceSource, label) => {
    expect(valueOf("Channel", [], { voiceSource })).toBe(label);
  });

  it("treats a call as settling for two minutes after its last change", () => {
    vi.useFakeTimers({ now: new Date(at(119)) });
    expect(isVoiceCallSettling(at(0))).toBe(true);
    vi.setSystemTime(new Date(at(120)));
    expect(isVoiceCallSettling(at(0))).toBe(false);
    expect(isVoiceCallSettling(at(3600))).toBe(false);
    expect(isVoiceCallSettling(undefined)).toBe(false);
    expect(isVoiceCallSettling(at(0), { status: "pending" })).toBe(true);
    expect(isVoiceCallSettling(at(0), { status: "completed" })).toBe(false);
    vi.useRealTimers();
  });

  it("measures duration to the recorded end instead of the last change", () => {
    expect(valueOf("Duration", [], { end: { endedAt: at(95) } })).toBe("1:35");
    expect(valueOf("Duration", [])).toBe("0:40");
  });

  it("shows missing details of an older call as not recorded", () => {
    const rows = [reply("a", 5)];
    for (const label of ["End reason", "Channel", "Mode", "Typical reply", "Slowest reply"])
      expect(valueOf(label, rows), label).toBe("Not recorded");
    expect(overviewOf(rows).tokens).toBeNull();
  });

  it("leaves the greeting and unmeasured turns out of the reply times", () => {
    const overview = overviewOf([
      reply("greeting", 1, timing(9000, { turn_kind: "intro" })),
      reply("typed", 2, timing(8000, { reference: "commit" })),
      reply("a", 5, timing(1000)),
      reply("b", 10, timing(2000)),
      reply("c", 15, timing(6000)),
    ]);
    expect(overview.typicalReplyMs).toBe(2000);
    expect(overview.slowestReplyMs).toBe(6000);
  });

  it("adds standard reply tokens to the realtime total", () => {
    const overview = overviewOf(
      [
        reply("standard", 5, { usage_metadata: { input_tokens: 100, output_tokens: 20 } }),
        reply("realtime", 10, { voice_engine: "realtime" }),
      ],
      { end: { usage: { inputTokens: 50, outputTokens: 5, isPartial: false } } },
    );
    expect(overview.tokens).toMatchObject({ inputTokens: 150, outputTokens: 25, isPartial: false });
  });

  it("counts tokens per model, naming it from the reply before the saved settings", () => {
    const usage = { usage_metadata: { input_tokens: 100, output_tokens: 20 } };
    const named = { ...usage, response_metadata: { model_name: "gpt-5-mini" } };
    const session = {
      schemaVersion: 1,
      recorded: true,
      mode: "test" as const,
      config: {
        llm: { model: "configured" },
        realtime: { model: "configured-realtime" },
        analysis: { enabled: true, model: { model: "reader" } },
      },
    };
    const modelsOf = (rows: VoiceHistoryMessageRow[], end: VoiceHistoryConversation["end"]) =>
      normalizeVoiceHistory({ ...conversation, end }, session, rows).overview.tokens?.models;
    const realtime = { inputTokens: 50, outputTokens: 5, isPartial: false };

    expect(
      modelsOf([reply("a", 5, named), reply("b", 10, named), reply("c", 15, usage)], {
        usage: { ...realtime, models: ["gpt-realtime"] },
      }),
    ).toEqual([
      { model: "gpt-realtime", inputTokens: 50, outputTokens: 5 },
      { model: "gpt-5-mini", inputTokens: 200, outputTokens: 40 },
      { model: "configured", inputTokens: 100, outputTokens: 20 },
    ]);
    expect(modelsOf([], { usage: realtime })?.[0].model).toBe("configured-realtime");
    expect(overviewOf([reply("a", 5, usage)]).tokens?.models[0].model).toBeNull();

    const analysis = { status: "completed" };
    expect(
      normalizeVoiceHistory({ ...conversation, analysis }, session, []).overview.analysis?.model,
    ).toBe("reader");
  });

  it("marks the total partial when a reply reported no tokens", () => {
    const overview = overviewOf([
      reply("a", 5, { usage_metadata: { input_tokens: 100, output_tokens: 20 } }),
      reply("b", 10),
    ]);
    expect(overview.tokens?.isPartial).toBe(true);
  });

  it("does not expect tokens from a handover confirmation question", () => {
    const overview = overviewOf([
      reply("a", 5, { usage_metadata: { input_tokens: 100, output_tokens: 20 } }),
      reply("question", 10, { pending_handover: { status: "pending" } }),
    ]);
    expect(overview.tokens?.isPartial).toBe(false);
  });

  it("groups tool runs and failures by name", () => {
    const call = (id: string, seconds: number, name: string, status: string) => [
      reply(`${id}-call`, seconds, { tool_calls: [{ tool_call_id: id, name, args: {} }] }),
      {
        id: `${id}-result`,
        role: "Tool",
        content: "out",
        createdOn: at(seconds + 1),
        metadata: { tool_call_id: id, name, status },
      },
    ];
    const { tools } = overviewOf([
      ...call("c1", 5, "search", "success"),
      ...call("c2", 10, "search", "error"),
      ...call("c3", 15, "book", "success"),
    ]);
    expect(tools.map(({ name, runs, failures }) => ({ name, runs, failures }))).toEqual([
      { name: "search", runs: 2, failures: 1 },
      { name: "book", runs: 1, failures: 0 },
    ]);
  });
});
