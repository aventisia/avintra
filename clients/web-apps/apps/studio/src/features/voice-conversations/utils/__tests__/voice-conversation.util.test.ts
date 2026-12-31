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
        status: "success",
        duration_ms: 42,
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
        toolCalls: [{ name: "lookup", durationMs: 42, status: "success" }],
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

describe("toVoiceConversationTurns latency", () => {
  it("keeps the full turn timing from stored metadata", () => {
    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.Assistant,
        "hi there",
        "2026-11-19T10:00:02.000Z",
        {
          voice_turn_timing: {
            stt_ms: 120,
            endpointing_ms: 80,
            llm_first_token_ms: 200,
            tts_first_audio_ms: 300,
            caller_to_speaking_ms: 700,
            ttft_ms: 250,
            duration_ms: 900,
            engine: "realtime",
            turn_kind: "caller",
            turn_index: 2,
            first_delta_ms: 90,
            t1_vad_end_ms: 10,
            t2_eot_ms: 20,
            t3_stt_final_ms: 30,
            t4_llm_start_ms: 40,
            t5_first_token_ms: 50,
            t6_tts_start_ms: 60,
            t7_first_tts_frame_ms: 70,
            t8_first_publish_ms: 80,
            tts_streamed: true,
          },
        },
      ),
    ]);

    expect(turns[0].latency).toMatchObject({
      speechToTextMs: 120,
      endpointingMs: 80,
      firstTokenMs: 200,
      firstAudioMs: 300,
      callerToSpeakingMs: 700,
      ttftMs: 250,
      durationMs: 900,
      engine: "realtime",
      turnKind: "caller",
      turnIndex: 2,
      firstDeltaMs: 90,
      t1VadEndMs: 10,
      t2EotMs: 20,
      t3SttFinalMs: 30,
      t4LlmStartMs: 40,
      t5FirstTokenMs: 50,
      t6TtsStartMs: 60,
      t7FirstTtsFrameMs: 70,
      t8FirstPublishMs: 80,
      ttsStreamed: true,
    });
  });

  it("drops a timing row without any usable field", () => {
    const turns = toVoiceConversationTurns([
      message("m1", ConversationMessageSenderEnum.Assistant, "hi", "2026-11-19T10:00:02.000Z", {
        voice_turn_timing: { engine: "", turn_kind: "", tts_streamed: "yes" },
      }),
    ]);

    expect(turns[0].latency).toBeUndefined();
  });

  it("keeps a human handoff marker as a visible agent turn", () => {
    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.Assistant,
        "A person handled this call.",
        "2026-11-19T10:00:02.000Z",
        { human_handoff: true },
      ),
    ]);

    expect(turns).toHaveLength(1);
    expect(turns[0]).toMatchObject({
      speaker: "agent",
      text: "A person handled this call.",
    });
  });

  it("attributes human-leg user rows to the human executive and other user rows to the caller", () => {
    const turns = toVoiceConversationTurns([
      message(
        "m1",
        ConversationMessageSenderEnum.User,
        "I can take it from here.",
        "2026-11-19T10:00:04.000Z",
        {
          voice_speaker: "human",
          voice_handoff_transcript: {
            transferId: "transfer-1",
            speaker: "human",
            participant: "human-transfer-1",
          },
        },
      ),
      message("m2", ConversationMessageSenderEnum.User, "Thanks.", "2026-11-19T10:00:08.000Z", {
        voice_speaker: "caller",
        voice_handoff_transcript: {
          transferId: "transfer-1",
          speaker: "caller",
          participant: "user-1",
        },
      }),
    ]);

    expect(turns.map((turn) => turn.speaker)).toEqual(["human", "caller"]);
  });
});
