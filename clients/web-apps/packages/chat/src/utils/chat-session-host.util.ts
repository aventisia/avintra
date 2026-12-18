import { type ConversationMessageLike } from "@avplatform/assistant-chat/conversation-messages";
import { type IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { type ChatSessionHost, type ChatStoredArtifact } from "../types/chat-session-host.type";

const SLIDE_TIMEOUT_MS = 120_000;

/** The session host for a Workspace API at `apiPath`, scoped by the app's `getHeaders`. */
export const createWorkspaceChatSessionHost = (
  apiPath: string,
  getHeaders: () => Record<string, string>,
): ChatSessionHost => {
  const conversations = `${apiPath}/assist/conversations`;
  const artifacts = `${apiPath}/assist/chat-artifacts`;
  return {
    getHeaders,
    createConversation: async (flowVersionId) =>
      (
        await axiosInstance.post<IHttpResponse<{ id: string; flowVersionId?: string | null }>>(
          conversations,
          { flowVersionId: flowVersionId ?? null },
          { headers: getHeaders() },
        )
      ).data.data,
    getMessages: async (conversationId) =>
      (
        await axiosInstance.get<IHttpResponse<ConversationMessageLike[]>>(
          `${conversations}/messages/${conversationId}`,
          { headers: getHeaders() },
        )
      ).data.data,
    setMessageFeedback: (conversationId, userTurn, rating) =>
      axiosInstance.put(
        `${conversations}/messages/${conversationId}/feedback`,
        { userTurn, rating },
        { headers: getHeaders() },
      ),
    artifacts: {
      list: async (conversationId) =>
        (
          await axiosInstance.get<IHttpResponse<ChatStoredArtifact[]>>(
            `${artifacts}/list/${conversationId}`,
            { headers: getHeaders() },
          )
        ).data.data ?? [],
      get: async (id) =>
        (
          await axiosInstance.get<IHttpResponse<ChatStoredArtifact>>(`${artifacts}/${id}`, {
            headers: getHeaders(),
          })
        ).data.data,
      create: async (artifact) =>
        (
          await axiosInstance.post<IHttpResponse<ChatStoredArtifact>>(artifacts, artifact, {
            headers: getHeaders(),
          })
        ).data.data,
      slideCount: async (id) =>
        (
          await axiosInstance.get<IHttpResponse<{ slideCount: number }>>(
            `${artifacts}/${id}/slides`,
            { headers: getHeaders(), timeout: SLIDE_TIMEOUT_MS },
          )
        ).data.data.slideCount,
      slide: async (id, number) =>
        (
          await axiosInstance.get<Blob>(`${artifacts}/${id}/slides/${number}`, {
            headers: getHeaders(),
            responseType: "blob",
            timeout: SLIDE_TIMEOUT_MS,
          })
        ).data,
    },
  };
};
