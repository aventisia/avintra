import {
  isVoiceCallSettling,
  normalizeVoiceHistory,
  toVoiceHistoryInput,
} from "@avplatform/assistant-chat";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { getHistory } from "../apis/agent-conversations.apis";
import {
  AGENT_CONVERSATIONS_QUERY_KEY,
  agentConversationsQueryOptions,
  isVoiceConversation,
} from "../utils/agent-conversations-query.util";
import { toVoiceCallActivity } from "../utils/voice-call-activity.util";
import {
  VOICE_LIVE_POLL_MS,
  isActiveVoiceHistory,
  voiceConversationPollMs,
} from "../utils/voice-conversation-live.util";
import { toVoiceConversationSummary } from "../utils/voice-conversation.util";

export const useVoiceConversations = (flowVersionId: string | undefined, pollWhenIdle = false) =>
  useQuery({
    ...agentConversationsQueryOptions(flowVersionId as string),
    enabled: Boolean(flowVersionId),
    refetchInterval: (query) => voiceConversationPollMs(query.state.data, pollWhenIdle),
    select: (response) => response.data.filter(isVoiceConversation).map(toVoiceConversationSummary),
  });

export const useVoiceConversationHistory = (conversationId: string | undefined) =>
  useQuery({
    queryKey: [AGENT_CONVERSATIONS_QUERY_KEY, conversationId, "history"],
    queryFn: () => getHistory(conversationId as string),
    enabled: Boolean(conversationId),
    refetchInterval: (query) =>
      isActiveVoiceHistory(query.state.data) ||
      isVoiceCallSettling(
        query.state.data?.data?.conversation.lastModifiedOn,
        query.state.data?.data?.analysis,
      )
        ? VOICE_LIVE_POLL_MS
        : false,
    select: (response) => {
      const history = response.data;
      const input = toVoiceHistoryInput(
        {
          id: history.conversation.id,
          flowVersionId: history.conversation.flowVersionId,
          channel: history.conversation.channel,
          voiceSource: history.conversation.voiceSource,
          status: history.conversation.status,
          createdOn: history.conversation.createdOn,
          lastModifiedOn: history.conversation.lastModifiedOn,
          end: history.end,
          analysis: history.analysis,
        },
        history.session
          ? {
              schemaVersion: history.session.schemaVersion,
              recorded: history.session.recorded,
              mode: history.session.mode,
              config: (history.session.config ?? null) as unknown as Record<string, unknown> | null,
            }
          : null,
        history.messages.map((message) => ({
          id: message.id,
          content: message.content,
          role: String(message.role),
          metadata: (message.metadata ?? null) as Record<string, unknown> | null,
          createdOn: message.createdOn,
        })),
      );
      return {
        view: normalizeVoiceHistory(input.conversation, input.session, input.rows),
        session: input.session,
        conversation: input.conversation,
      };
    },
  });

/** Call activity of one version over the last `dayCount` days, shaped like agent run activity. */
export const useVoiceCallActivity = (flowVersionId: string | undefined, dayCount: number) => {
  const { data, isLoading, isError } = useVoiceConversations(flowVersionId);
  const activity = useMemo(
    () => (data ? toVoiceCallActivity(data, dayCount) : undefined),
    [data, dayCount],
  );
  return { activity, isLoading, isError };
};
