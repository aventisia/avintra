import type { IHttpResponse } from "@avplatform/ui/dtos";
import { describe, expect, it } from "vitest";

import type { AdminConversationDto } from "../../dtos/conversations-table-dto";
import { ConversationChannelEnum } from "../../enums/conversation-channel.enum";
import { ConversationStatusEnum } from "../../enums/conversation-status-enum";
import {
  hasActiveVoiceConversation,
  isActiveVoiceConversationResponse,
} from "../conversation-live.util";

const response = <T>(data: T): IHttpResponse<T> => ({ data, statusCode: 200, message: "OK" });

const conversation = (
  status: ConversationStatusEnum,
  channel = ConversationChannelEnum.Voice,
): AdminConversationDto => ({
  id: "conversation",
  title: "Call",
  timestamp: new Date("2026-12-25T10:00:00.000Z"),
  status,
  channel,
  userId: "user",
  firstName: "Ada",
  lastName: "Lovelace",
  flowVersionId: "version",
  versionNumber: 1,
});

describe("conversation live polling", () => {
  it("polls detail and list responses while a voice call is active", () => {
    const active = conversation(ConversationStatusEnum.Active);

    expect(isActiveVoiceConversationResponse(response(active))).toBe(true);
    expect(hasActiveVoiceConversation(response([active]))).toBe(true);
  });

  it("does not poll active chat conversations or completed voice calls", () => {
    const chat = conversation(ConversationStatusEnum.Active, ConversationChannelEnum.Chat);
    const completed = conversation(ConversationStatusEnum.Completed);

    expect(isActiveVoiceConversationResponse(response(chat))).toBe(false);
    expect(isActiveVoiceConversationResponse(response(completed))).toBe(false);
    expect(hasActiveVoiceConversation(response([chat, completed]))).toBe(false);
    expect(isActiveVoiceConversationResponse(undefined)).toBe(false);
  });
});
