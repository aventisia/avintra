import type { IHttpResponse } from "@avplatform/ui/dtos";
import { describe, expect, it } from "vitest";

import type { ConversationDto } from "../../dtos/conversation.dto";
import type { VoiceConversationHistoryDto } from "../../dtos/voice-history.dto";
import { ConversationChannelEnum } from "../../enums/conversation-channel.enum";
import { ConversationStatusEnum } from "../../enums/conversation-status.enum";
import {
  VOICE_IDLE_POLL_MS,
  VOICE_LIVE_POLL_MS,
  hasActiveVoiceConversation,
  isActiveVoiceHistory,
  voiceConversationPollMs,
} from "../voice-conversation-live.util";

const response = <T>(data: T): IHttpResponse<T> => ({ data, statusCode: 200, message: "OK" });

const conversation = (
  status: ConversationStatusEnum,
  channel = ConversationChannelEnum.Voice,
): ConversationDto => ({
  id: "conversation",
  userId: "user",
  flowVersionId: "version",
  title: "Call",
  status,
  channel,
  createdOn: "2026-12-25T10:00:00.000Z",
  lastModifiedOn: "2026-12-25T10:00:00.000Z",
});

const history = (status: string): VoiceConversationHistoryDto => ({
  conversation: {
    id: "conversation",
    flowVersionId: "version",
    channel: ConversationChannelEnum.Voice,
    voiceSource: "Studio",
    status,
    createdOn: "2026-12-25T10:00:00.000Z",
    lastModifiedOn: "2026-12-25T10:00:00.000Z",
    userId: "user",
  },
  messages: [],
});

describe("voice conversation live polling", () => {
  it("polls the call list faster while a voice call is active", () => {
    const active = response([conversation(ConversationStatusEnum.Active)]);

    expect(hasActiveVoiceConversation(active)).toBe(true);
    expect(voiceConversationPollMs(active, false)).toBe(VOICE_LIVE_POLL_MS);
  });

  it("ignores active chat conversations and completed calls", () => {
    const idle = response([
      conversation(ConversationStatusEnum.Active, ConversationChannelEnum.Chat),
      conversation(ConversationStatusEnum.Completed),
    ]);

    expect(hasActiveVoiceConversation(idle)).toBe(false);
    expect(voiceConversationPollMs(idle, false)).toBe(false);
    expect(voiceConversationPollMs(idle, true)).toBe(VOICE_IDLE_POLL_MS);
  });

  it("polls a voice history while its call is active and stops on a terminal status", () => {
    expect(isActiveVoiceHistory(response(history("Active")))).toBe(true);
    expect(isActiveVoiceHistory(response(history("active")))).toBe(true);
    expect(isActiveVoiceHistory(response(history("Completed")))).toBe(false);
    expect(isActiveVoiceHistory(undefined)).toBe(false);
  });
});
