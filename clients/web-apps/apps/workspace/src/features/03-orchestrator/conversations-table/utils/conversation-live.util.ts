import type { IHttpResponse } from "@avplatform/ui/dtos";

import type { AdminConversationDto } from "../dtos/conversations-table-dto";
import { ConversationChannelEnum } from "../enums/conversation-channel.enum";
import { ConversationStatusEnum } from "../enums/conversation-status-enum";

export const CONVERSATION_LIVE_POLL_MS = 2_000;
export const CONVERSATION_LIST_POLL_MS = 15_000;

const isActiveStatus = (status: unknown): boolean =>
  typeof status === "string" &&
  status.toLowerCase() === ConversationStatusEnum.Active.toLowerCase();

export const isActiveVoiceConversation = (
  conversation: AdminConversationDto | null | undefined,
): boolean =>
  conversation?.channel === ConversationChannelEnum.Voice && isActiveStatus(conversation.status);

export const isActiveVoiceConversationResponse = (
  response: IHttpResponse<AdminConversationDto> | null | undefined,
): boolean => isActiveVoiceConversation(response?.data);

export const hasActiveVoiceConversation = (
  response: IHttpResponse<AdminConversationDto[]> | null | undefined,
): boolean => Boolean(response?.data?.some(isActiveVoiceConversation));
