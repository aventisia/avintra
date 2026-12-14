import { describe, expect, it } from "vitest";

import type { ConversationMessageDto } from "../../dtos/conversation.dto";
import { ConversationMessageSenderEnum } from "../../enums/conversation-message-sender.enum";
import type { VoiceConversationSummary } from "../../types/voice-conversation.type";
import {
  groupConversationsByDay,
  toActiveTurnId,
  toVoiceConversationTurns,
} from "../voice-conversation.util";

const call = (id: string, startedAt: string): VoiceConversationSummary => ({
  id,
  title: id,
  startedAt,
  durationMs: 0,
  outcome: "completed",
});

const message = (
  id: string,
  role: ConversationMessageSenderEnum,
  content: string,
  createdOn: string,
  metadata?: Record<string, unknown>,
): ConversationMessageDto => ({
  id,
  conversationId: "conversation",
  flowVersionId: "version",
  content,
  role,
  createdOn,
  metadata,
});

describe("toVoiceConversationTurns", () => {
  it("dates every caption from its stored message", () => {
    const turns = toVoiceConversationTurns([
      message("m1", ConversationMessageSenderEnum.User, "hello", "2026-11-19T10:00:00.000Z"),
      message("m2", ConversationMessageSenderEnum.Assistant, "hi", "2026-11-19T10:00:02.000Z"),
    ]);

    expect(turns.map((turn) => turn.createdAt)).toEqual([
      "2026-11-19T10:00:00.000Z",
      "2026-11-19T10:00:02.000Z",
    ]);
  });

  it("dates a trailing tool-only turn from the last tool message", () => {
    const turns = toVoiceConversationTurns([
      message("m1", ConversationMessageSenderEnum.User, "search", "2026-11-19T10:00:00.000Z"),
      message("m2", ConversationMessageSenderEnum.Tool, "", "2026-11-19T10:00:01.000Z", {
        name: "search",
      }),
    ]);

    expect(turns[1]).toMatchObject({
      id: "tool-calls",
      createdAt: "2026-11-19T10:00:01.000Z",
    });
  });

  it("shows only the caller's words when the stored message carries injected knowledge base context", () => {
    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.User,
        "[Knowledge Base Context]\nrefunds take 30 days\n[/Knowledge Base Context]\n\nwhat is the refund policy?",
        "2026-11-19T10:00:00.000Z",
      ),
    ]);

    expect(turns).toEqual([
      {
        id: "m1",
        speaker: "caller",
        text: "what is the refund policy?",
        createdAt: "2026-11-19T10:00:00.000Z",
      },
    ]);
  });

  it("keeps an unclosed knowledge base block as the caller's words", () => {
    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.User,
        "[Knowledge Base Context]\nrefunds take 30 days",
        "2026-11-19T10:00:00.000Z",
      ),
    ]);

    expect(turns[0].text).toBe("[Knowledge Base Context]\nrefunds take 30 days");
  });

  it("keeps the knowledge base marker in an agent turn", () => {
    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.Assistant,
        "The [Knowledge Base Context] block is model-only.",
        "2026-11-19T10:00:00.000Z",
      ),
    ]);

    expect(turns[0].text).toBe("The [Knowledge Base Context] block is model-only.");
  });

  it("drops a caller row that only carried knowledge base context", () => {
    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.User,
        "[Knowledge Base Context]\nrefunds take 30 days\n[/Knowledge Base Context]",
        "2026-11-19T10:00:00.000Z",
      ),
    ]);

    expect(turns).toEqual([]);
  });

  it("carries to the assistant turn the tools it consumed", () => {
    const turns = toVoiceConversationTurns([
      message("m1", ConversationMessageSenderEnum.Tool, "", "2026-11-19T10:00:01.000Z", {
        name: "search",
      }),
      message(
        "m2",
        ConversationMessageSenderEnum.Assistant,
        "found it",
        "2026-11-19T10:00:02.000Z",
      ),
      message("m3", ConversationMessageSenderEnum.Tool, "", "2026-11-19T10:00:03.000Z", {
        name: "lookup",
      }),
    ]);

    expect(turns).toEqual([
      {
        id: "m2",
        speaker: "agent",
        text: "found it",
        createdAt: "2026-11-19T10:00:02.000Z",
        toolCalls: [{ name: "search" }],
      },
      {
        id: "tool-calls",
        speaker: "agent",
        text: "",
        createdAt: "2026-11-19T10:00:03.000Z",
        toolCalls: [{ name: "lookup" }],
      },
    ]);
  });

  it("labels each assistant turn from its stored identity", () => {
    const primary = {
      id: "flow-primary",
      name: "Support Agent",
      versionId: "version-primary",
      role: "primary",
      depth: 0,
    };
    const manager = {
      id: "flow-manager",
      name: "Billing Manager",
      versionId: "version-manager",
      role: "manager",
      depth: 1,
    };

    const turns = toVoiceConversationTurns([
      message("m1", ConversationMessageSenderEnum.Assistant, "hi", "2026-11-19T10:00:00.000Z", {
        agent: primary,
      }),
      message(
        "m2",
        ConversationMessageSenderEnum.Assistant,
        "refunded",
        "2026-11-19T10:00:02.000Z",
        {
          agent: manager,
        },
      ),
    ]);

    expect(turns[0].agent).toEqual(primary);
    expect(turns[1].agent).toEqual(manager);
  });

  it("leaves old rows without identity to the static agent name", () => {
    const turns = toVoiceConversationTurns([
      message("m1", ConversationMessageSenderEnum.Assistant, "hi", "2026-11-19T10:00:00.000Z"),
    ]);

    expect(turns[0].agent).toBeUndefined();
  });

  it("rebuilds a realtime handover divider from the manager row", () => {
    const handover = {
      requestId: "request-1",
      from: {
        id: "flow-primary",
        name: "Support Agent",
        versionId: "v1",
        role: "primary",
        depth: 0,
      },
      to: {
        id: "flow-manager",
        name: "Billing Manager",
        versionId: "v2",
        role: "manager",
        depth: 1,
      },
      reason: "billing dispute",
    };

    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.Assistant,
        "I can help.",
        "2026-11-19T10:00:00.000Z",
        {
          voice_handover: handover,
        },
      ),
    ]);

    expect(turns[0].handover).toEqual({
      requestId: "request-1",
      phase: "completed",
      from: handover.from,
      to: handover.to,
      reason: "billing dispute",
    });
  });

  it("rebuilds a pipeline handover divider from the transcript frames", () => {
    const from = {
      id: "flow-primary",
      name: "Support Agent",
      versionId: "v1",
      role: "primary",
      depth: 0,
    };
    const to = {
      id: "flow-manager",
      name: "Billing Manager",
      versionId: "v2",
      role: "manager",
      depth: 1,
    };

    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.Assistant,
        "handing over",
        "2026-11-19T10:00:00.000Z",
      ),
      message("m2", ConversationMessageSenderEnum.Assistant, "", "2026-11-19T10:00:01.000Z", {
        ui_transcript: true,
        frames: [
          {
            type: "handover",
            output: { requestId: "request-1", from, to, reason: "billing dispute" },
          },
        ],
      }),
      message(
        "m3",
        ConversationMessageSenderEnum.Assistant,
        "refunded",
        "2026-11-19T10:00:02.000Z",
      ),
    ]);

    expect(turns).toHaveLength(3);
    expect(turns[1].handover?.to.name).toBe("Billing Manager");
    expect(turns[1].text).toBe("");
    expect(turns[2].text).toBe("refunded");
  });
});

describe("toActiveTurnId", () => {
  const turns = [
    {
      id: "caller-1",
      speaker: "caller" as const,
      text: "hello",
      createdAt: "2026-11-19T10:00:01.000Z",
    },
    { id: "agent-1", speaker: "agent" as const, text: "hi", createdAt: "2026-11-19T10:00:05.000Z" },
    {
      id: "caller-2",
      speaker: "caller" as const,
      text: "bye",
      createdAt: "2026-11-19T10:00:09.000Z",
    },
  ];
  const startedAt = "2026-11-19T10:00:00.000Z";

  it("follows the turn whose stored offset has been reached", () => {
    expect(toActiveTurnId(turns, startedAt, 3)).toBe("caller-1");
    expect(toActiveTurnId(turns, startedAt, 7)).toBe("agent-1");
    expect(toActiveTurnId(turns, startedAt, 12)).toBe("caller-2");
  });

  it("highlights nothing before the first turn or without a start time", () => {
    expect(toActiveTurnId(turns, startedAt, 0.5)).toBeUndefined();
    expect(toActiveTurnId(turns, undefined, 7)).toBeUndefined();
  });

  it("skips turns whose stored time does not parse", () => {
    const broken = [
      { id: "broken", speaker: "caller" as const, text: "?", createdAt: "not-a-date" },
      { id: "valid", speaker: "agent" as const, text: "!", createdAt: "2026-11-19T10:00:05.000Z" },
    ];

    expect(toActiveTurnId(broken, startedAt, 7)).toBe("valid");
  });

  it("skips turns stamped before the recording began", () => {
    const skewed = [
      { id: "early", speaker: "caller" as const, text: "?", createdAt: "2026-11-19T09:59:58.000Z" },
      {
        id: "in-call",
        speaker: "agent" as const,
        text: "!",
        createdAt: "2026-11-19T10:00:05.000Z",
      },
    ];

    expect(toActiveTurnId(skewed, startedAt, 1)).toBeUndefined();
    expect(toActiveTurnId(skewed, startedAt, 7)).toBe("in-call");
  });
});

describe("groupConversationsByDay", () => {
  it("groups calls by local day, newest day and newest call first", () => {
    const morning = new Date(2026, 10, 17, 9, 0);
    const evening = new Date(2026, 10, 17, 18, 0);
    const yesterday = new Date(2026, 10, 16, 12, 0);

    const days = groupConversationsByDay([
      call("morning", morning.toISOString()),
      call("yesterday", yesterday.toISOString()),
      call("evening", evening.toISOString()),
    ]);

    expect(days.map((day) => day.date)).toEqual([evening.toDateString(), yesterday.toDateString()]);
    expect(days[0]).toMatchObject({ startedAt: evening.getTime() });
    expect(days[0].entries.map((entry) => entry.id)).toEqual(["evening", "morning"]);
    expect(days[1].entries.map((entry) => entry.id)).toEqual(["yesterday"]);
  });

  it("leaves out calls whose start time does not parse", () => {
    const days = groupConversationsByDay([
      call("broken", "not-a-date"),
      call("valid", new Date(2026, 10, 17, 9, 0).toISOString()),
    ]);

    expect(days).toHaveLength(1);
    expect(days[0].entries.map((entry) => entry.id)).toEqual(["valid"]);
  });
});
