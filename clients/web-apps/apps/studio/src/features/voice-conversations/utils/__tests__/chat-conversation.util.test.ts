import { describe, expect, it } from "vitest";

import type { ConversationDto } from "../../dtos/conversation.dto";
import { ConversationChannelEnum } from "../../enums/conversation-channel.enum";
import { ConversationStatusEnum } from "../../enums/conversation-status.enum";
import { groupChatConversationsByDay, toChatConversationSummary } from "../chat-conversation.util";

const conversation = (
  id: string,
  createdAt: string,
  overrides: Partial<ConversationDto> = {},
): ConversationDto => ({
  id,
  userId: "user",
  flowVersionId: "version",
  title: id,
  status: ConversationStatusEnum.Completed,
  channel: ConversationChannelEnum.Chat,
  createdOn: createdAt,
  lastModifiedOn: createdAt,
  ...overrides,
});

describe("toChatConversationSummary", () => {
  it("maps the stored conversation fields", () => {
    const summary = toChatConversationSummary(
      conversation("c1", "2026-11-19T10:00:00.000Z", {
        title: "Refund question",
        lastModifiedOn: "2026-11-19T10:05:00.000Z",
      }),
    );

    expect(summary).toEqual({
      id: "c1",
      title: "Refund question",
      startedAt: "2026-11-19T10:00:00.000Z",
      lastModifiedOn: "2026-11-19T10:05:00.000Z",
    });
  });
});

describe("groupChatConversationsByDay", () => {
  it("groups conversations by day, newest day and newest conversation first", () => {
    const dayOneMorning = new Date(2026, 10, 10, 9, 0).toISOString();
    const dayOneEvening = new Date(2026, 10, 10, 18, 0).toISOString();
    const dayTwo = new Date(2026, 10, 11, 12, 0).toISOString();
    const days = groupChatConversationsByDay([
      toChatConversationSummary(conversation("one-morning", dayOneMorning)),
      toChatConversationSummary(conversation("one-evening", dayOneEvening)),
      toChatConversationSummary(conversation("two", dayTwo)),
    ]);

    expect(days).toHaveLength(2);
    expect(days[0].entries.map((entry) => entry.id)).toEqual(["two"]);
    expect(days[1].entries.map((entry) => entry.id)).toEqual(["one-evening", "one-morning"]);
  });

  it("drops conversations without a valid start date", () => {
    const valid = new Date(2026, 10, 10, 12, 0).toISOString();
    const days = groupChatConversationsByDay([
      toChatConversationSummary(conversation("invalid", "not-a-date")),
      toChatConversationSummary(conversation("valid", valid)),
    ]);

    expect(days).toHaveLength(1);
    expect(days[0].entries.map((entry) => entry.id)).toEqual(["valid"]);
  });
});
