import { describe, expect, it } from "vitest";

import { formatVoiceHistoryMessageTime, normalizeVoiceHistory } from "./voice-history-adapter.util";

const conversation = {
  id: "conv-1",
  createdOn: "2026-12-09T10:00:00.000Z",
  lastModifiedOn: "2026-12-09T10:02:00.000Z",
  status: "Completed",
};

const session = {
  schemaVersion: 1,
  recorded: true,
  mode: "test" as const,
  config: null,
};

describe("normalizeVoiceHistory", () => {
  it("maps caller and agent messages with offsets", () => {
    const view = normalizeVoiceHistory(conversation, session, [
      { id: "m1", content: "hello", role: "User", createdOn: "2026-12-09T10:00:10.000Z" },
      { id: "m2", content: "hi there", role: "Assistant", createdOn: "2026-12-09T10:00:20.000Z" },
    ]);

    expect(view.stats.messages).toBe(2);
    expect(view.stats.userTurns).toBe(1);
    expect(view.stats.durationMs).toBe(120000);
    expect(view.items[0].elapsedMs).toBe(10000);
    expect(view.events[0].title).toBe("Session started");
    expect(view.events[view.events.length - 1].title).toContain("completed");
  });

  it("dedupes one tool across tool_calls, frames, and tool rows", () => {
    const view = normalizeVoiceHistory(conversation, session, [
      {
        id: "ui-1",
        content: "",
        role: "Assistant",
        createdOn: "2026-12-09T10:00:15.000Z",
        metadata: {
          ui_transcript: true,
          frames: [
            {
              type: "tool_call",
              output: { tool_call_id: "call-1", name: "search", args: { q: "x" } },
            },
          ],
        },
      },
      {
        id: "a-1",
        content: "done",
        role: "Assistant",
        createdOn: "2026-12-09T10:00:16.000Z",
        metadata: { tool_calls: [{ tool_call_id: "call-1", name: "search", args: { q: "x" } }] },
      },
      {
        id: "t-1",
        content: "result",
        role: "Tool",
        createdOn: "2026-12-09T10:00:17.000Z",
        metadata: { tool_call_id: "call-1", name: "search", status: "ok" },
      },
    ]);

    expect(view.stats.toolCalls).toBe(1);
    expect(view.items.filter((item) => item.kind === "tool_call")).toHaveLength(1);
    expect(view.items.filter((item) => item.kind === "tool_result")).toHaveLength(1);
  });

  it("marks interrupted only when recorded and keeps legacy explicit", () => {
    const interrupted = normalizeVoiceHistory(conversation, session, [
      {
        id: "a-1",
        content: "partial",
        role: "Assistant",
        createdOn: "2026-12-09T10:00:16.000Z",
        metadata: { voice_history: { interrupted: true } },
      },
    ]);
    expect(interrupted.items[0]).toMatchObject({ kind: "message", interrupted: true });

    const plain = normalizeVoiceHistory(conversation, session, [
      { id: "a-2", content: "full", role: "Assistant", createdOn: "2026-12-09T10:00:16.000Z" },
    ]);
    expect(plain.items[0]).toMatchObject({ kind: "message", interrupted: false });

    const legacy = normalizeVoiceHistory(conversation, null, [
      { id: "a-3", content: "old", role: "Assistant", createdOn: "2026-12-09T10:00:16.000Z" },
    ]);
    expect(legacy.isLegacy).toBe(true);
    expect(legacy.isReconstructed).toBe(true);

    const empty = normalizeVoiceHistory(conversation, session, []);
    expect(empty.isEmpty).toBe(true);
    expect(empty.events[0].title).toBe("Session started");
  });

  it("formats message time with seconds", () => {
    expect(formatVoiceHistoryMessageTime("not-a-date")).toBe("-");
    expect(formatVoiceHistoryMessageTime("2026-12-09T10:00:10.000Z")).toMatch(/:\d{2}:/);
  });

  it("strips the knowledge base block from caller text", () => {
    const view = normalizeVoiceHistory(conversation, session, [
      {
        id: "m1",
        content: "[Knowledge Base Context]\nsecret docs\n[/Knowledge Base Context]\n\nhello",
        role: "User",
        createdOn: "2026-12-09T10:00:10.000Z",
      },
    ]);
    expect(view.items).toHaveLength(1);
    expect(view.items[0]).toMatchObject({ kind: "message", text: "hello" });
  });

  it("dates frames-only tools from their carrier message", () => {
    const view = normalizeVoiceHistory(conversation, session, [
      {
        id: "ui-late",
        content: "",
        role: "Assistant",
        createdOn: "2026-12-09T10:00:15.000Z",
        metadata: {
          ui_transcript: true,
          frames: [{ type: "tool_call", output: { tool_call_id: "late", name: "late-tool" } }],
        },
      },
      {
        id: "ui-early",
        content: "",
        role: "Assistant",
        createdOn: "2026-12-09T10:00:10.000Z",
        metadata: {
          ui_transcript: true,
          frames: [{ type: "tool_call", output: { tool_call_id: "early", name: "early-tool" } }],
        },
      },
    ]);
    const calls = view.items.filter((item) => item.kind === "tool_call");
    expect(calls.map((item) => (item.kind === "tool_call" ? item.callId : ""))).toEqual([
      "early",
      "late",
    ]);
    expect(calls[0]).toMatchObject({ createdAt: "2026-12-09T10:00:10.000Z" });
    expect(calls[1]).toMatchObject({ createdAt: "2026-12-09T10:00:15.000Z" });
  });

  it("maps system and unknown roles to system items", () => {
    const view = normalizeVoiceHistory(conversation, session, [
      {
        id: "s1",
        content: "handoff complete",
        role: "System",
        createdOn: "2026-12-09T10:00:10.000Z",
      },
      {
        id: "u1",
        content: "mystery row",
        role: "Custom",
        createdOn: "2026-12-09T10:00:11.000Z",
      },
    ]);
    expect(view.items).toHaveLength(2);
    expect(view.items[0]).toMatchObject({ kind: "system", text: "handoff complete" });
    expect(view.items[1]).toMatchObject({ kind: "system", text: "mystery row" });
  });

  it("falls back an unknown session mode to not_recorded", () => {
    const view = normalizeVoiceHistory(
      conversation,
      { ...session, mode: "archived" as unknown as "test" },
      [
        {
          id: "m1",
          content: "hi",
          role: "Assistant",
          createdOn: "2026-12-09T10:00:10.000Z",
        },
      ],
    );
    expect(view.events[0].description).toContain("not_recorded");
    expect(view.events[0].description).not.toContain("archived");
  });

  it("sorts invalid dates last without crashing", () => {
    const view = normalizeVoiceHistory(conversation, session, [
      {
        id: "broken",
        content: "broken",
        role: "Assistant",
        createdOn: "not-a-date",
      },
      {
        id: "valid",
        content: "valid",
        role: "Assistant",
        createdOn: "2026-12-09T10:00:10.000Z",
      },
    ]);
    expect(view.items.map((item) => item.id)).toEqual(["valid", "broken"]);
  });
});
