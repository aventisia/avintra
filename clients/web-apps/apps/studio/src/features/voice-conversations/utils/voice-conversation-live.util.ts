import type { IHttpResponse } from "@avplatform/ui/dtos";

import type { ConversationDto } from "../dtos/conversation.dto";
import type { VoiceConversationHistoryDto } from "../dtos/voice-history.dto";
import { ConversationChannelEnum } from "../enums/conversation-channel.enum";
import { ConversationStatusEnum } from "../enums/conversation-status.enum";

export const VOICE_LIVE_POLL_MS = 2_000;
export const VOICE_IDLE_POLL_MS = 10_000;

const isActiveStatus = (status: unknown): boolean =>
  typeof status === "string" &&
  status.toLowerCase() === ConversationStatusEnum.Active.toLowerCase();

export const hasActiveVoiceConversation = (
  response: IHttpResponse<ConversationDto[]> | undefined,
): boolean =>
  response?.data?.some(
    (conversation) =>
      conversation.channel === ConversationChannelEnum.Voice && isActiveStatus(conversation.status),
  ) ?? false;

export const isActiveVoiceHistory = (
  response: IHttpResponse<VoiceConversationHistoryDto> | undefined,
): boolean => isActiveStatus(response?.data?.conversation?.status);

export const voiceConversationPollMs = (
  response: IHttpResponse<ConversationDto[]> | undefined,
  pollWhenIdle: boolean,
): number | false => {
  if (hasActiveVoiceConversation(response)) return VOICE_LIVE_POLL_MS;
  return pollWhenIdle ? VOICE_IDLE_POLL_MS : false;
};
