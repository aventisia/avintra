import { type ConversationMessageLike } from "@avplatform/assistant-chat/conversation-messages";
import { type IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import {
  type ChatAutomation,
  type ChatAutomationRun,
  type ChatAutomationRunFile,
} from "../types/chat-automation.type.ee";
import { type ChatSessionHost, type ChatStoredArtifact } from "../types/chat-session-host.type";

const SLIDE_TIMEOUT_MS = 120_000;
const RUN_TIMEOUT_MS = 480_000;

/** The session host for a Workspace API at `apiPath`, scoped by the app's `getHeaders`. */
export const createWorkspaceChatSessionHost = (
  apiPath: string,
  getHeaders: () => Record<string, string>,
): ChatSessionHost => {
  const conversations = `${apiPath}/assist/conversations`;
  const artifacts = `${apiPath}/assist/chat-artifacts`;
  const automations = `${apiPath}/assist/chat-automations`;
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
    automations: {
      list: async (conversationId) =>
        (
          await axiosInstance.get<IHttpResponse<ChatAutomation[]>>(
            `${automations}/list/${conversationId}`,
            { headers: getHeaders() },
          )
        ).data.data ?? [],
      run: async (id) =>
        (
          await axiosInstance.post<IHttpResponse<ChatAutomationRun>>(
            `${automations}/${id}/run`,
            null,
            { headers: getHeaders(), timeout: RUN_TIMEOUT_MS },
          )
        ).data.data,
      runFile: async (id, outputName) =>
        (
          await axiosInstance.get<IHttpResponse<ChatAutomationRunFile>>(
            `${automations}/${id}/latest-run/file`,
            { headers: getHeaders(), params: { outputName } },
          )
        ).data.data,
    },
  };
};
