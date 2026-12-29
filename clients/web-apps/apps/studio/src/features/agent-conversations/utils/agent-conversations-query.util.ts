import { QueryClient, queryOptions } from "@tanstack/react-query";

import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getActiveConversations } from "../apis/agent-conversations.apis";
import type { ConversationDto } from "../dtos/conversation.dto";
import { ConversationChannelEnum } from "../enums/conversation-channel.enum";

export const AGENT_CONVERSATIONS_QUERY_KEY = "agent-conversations";

export const agentConversationsQueryOptions = (flowVersionId: string) =>
  queryOptions({
    queryKey: [AGENT_CONVERSATIONS_QUERY_KEY, flowVersionId],
    queryFn: () => getActiveConversations(flowVersionId),
  });

export const isVoiceConversation = (conversation: ConversationDto) =>
  conversation.channel === ConversationChannelEnum.Voice;

export const isChatConversation = (conversation: ConversationDto) =>
  conversation.channel === ConversationChannelEnum.Chat;

/** Fetches the conversations for the version in the URL and counts them; `null` when the URL names no version. */
export const countAgentConversations = async (
  queryClient: QueryClient,
  searchParams: URLSearchParams,
): Promise<number | null> => {
  const versionId = searchParams.get("v") || "";
  if (!versionId) return null;

  const response = await queryClient.fetchQuery(agentConversationsQueryOptions(versionId));
  const matchesConversation = useCurrentFlowStore.getState().isChatAgent
    ? isChatConversation
    : isVoiceConversation;
  return response.data?.filter(matchesConversation).length ?? 0;
};
