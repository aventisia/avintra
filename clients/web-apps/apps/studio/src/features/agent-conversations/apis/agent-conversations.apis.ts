import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

import type { ConversationDto, ConversationMessageDto } from "../dtos/conversation.dto";
import type { VoiceConversationHistoryDto } from "../dtos/voice-history.dto";
import type { VoiceRecordingDto } from "../dtos/voice-recording.dto";

const conversationsAPIURL = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/conversations`;
const voiceAPIURL = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/voice`;
const voiceRecordingAPIURL = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/voice/sessions`;

/**
 * Retrieves active conversations for a specific flow version.
 */
export const getActiveConversations = (flowVersionId: string) =>
  axiosInstance
    .get<IHttpResponse<ConversationDto[]>>(`${conversationsAPIURL}/${flowVersionId}/active`, {
      headers: getStudioSpaceHeaders(),
    })
    .then((res) => res.data);

/**
 * Gets all messages for a conversation (full history).
 */
export const getMessages = (conversationId: string) =>
  axiosInstance
    .get<IHttpResponse<ConversationMessageDto[]>>(
      `${conversationsAPIURL}/messages/${conversationId}`,
      { headers: getStudioSpaceHeaders() },
    )
    .then((res) => res.data);

/**
 * Retrieves the short-lived download URL for one of the caller's voice recordings.
 */
export const getRecording = (conversationId: string) =>
  axiosInstance
    .get<IHttpResponse<VoiceRecordingDto | null>>(
      `${voiceRecordingAPIURL}/${conversationId}/recording`,
      { headers: getStudioSpaceHeaders() },
    )
    .then((res) => res.data);

/**
 * Retrieves one caller-owned voice conversation with its history envelope.
 */
export const getHistory = (conversationId: string) =>
  axiosInstance
    .get<IHttpResponse<VoiceConversationHistoryDto>>(
      `${voiceAPIURL}/conversations/${conversationId}/history`,
      { headers: getStudioSpaceHeaders() },
    )
    .then((res) => res.data);
