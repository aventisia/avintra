import { QueryClient } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getActiveConversations } from "../../apis/voice-conversations.apis";
import type { ConversationDto } from "../../dtos/conversation.dto";
import { ConversationChannelEnum } from "../../enums/conversation-channel.enum";
import { ConversationStatusEnum } from "../../enums/conversation-status.enum";
import { isChatConversation, isVoiceConversation } from "../voice-conversations-query.util";
import { countVoiceConversations } from "../voice-conversations-query.util";

vi.mock("../../apis/voice-conversations.apis", () => ({
  getActiveConversations: vi.fn(),
}));

const conversation = (id: string, channel: ConversationChannelEnum): ConversationDto => ({
  id,
  userId: "user",
  flowVersionId: "version-1",
  title: id,
  status: ConversationStatusEnum.Completed,
  channel,
  createdOn: "2026-11-19T10:00:00.000Z",
  lastModifiedOn: "2026-11-19T10:00:00.000Z",
});

describe("conversation channel filters", () => {
  it("distinguishes chat and voice conversations", () => {
    const chat = conversation("chat", ConversationChannelEnum.Chat);
    const voice = conversation("voice", ConversationChannelEnum.Voice);

    expect(isChatConversation(chat)).toBe(true);
    expect(isChatConversation(voice)).toBe(false);
    expect(isVoiceConversation(voice)).toBe(true);
    expect(isVoiceConversation(chat)).toBe(false);
  });
});

describe("countVoiceConversations", () => {
  afterEach(() => {
    useCurrentFlowStore.setState({ isChatAgent: false, isVoiceAgent: false });
    vi.clearAllMocks();
  });

  it("counts chat conversations when a chat agent is open", async () => {
    vi.mocked(getActiveConversations).mockResolvedValue({
      data: [
        conversation("chat-1", ConversationChannelEnum.Chat),
        conversation("chat-2", ConversationChannelEnum.Chat),
        conversation("voice-1", ConversationChannelEnum.Voice),
      ],
    } as Awaited<ReturnType<typeof getActiveConversations>>);
    useCurrentFlowStore.setState({ isChatAgent: true });

    const count = await countVoiceConversations(
      new QueryClient(),
      new URLSearchParams("v=version-1"),
    );

    expect(count).toBe(2);
  });

  it("counts voice conversations when a voice agent is open", async () => {
    vi.mocked(getActiveConversations).mockResolvedValue({
      data: [
        conversation("chat-1", ConversationChannelEnum.Chat),
        conversation("voice-1", ConversationChannelEnum.Voice),
      ],
    } as Awaited<ReturnType<typeof getActiveConversations>>);
    useCurrentFlowStore.setState({ isChatAgent: false, isVoiceAgent: true });

    const count = await countVoiceConversations(
      new QueryClient(),
      new URLSearchParams("v=version-1"),
    );

    expect(count).toBe(1);
  });

  it("returns null when no version is in the URL", async () => {
    const count = await countVoiceConversations(new QueryClient(), new URLSearchParams());

    expect(count).toBeNull();
    expect(getActiveConversations).not.toHaveBeenCalled();
  });
});
