import { useQuery } from "@tanstack/react-query";

import { getMessages } from "../apis/agent-conversations.apis";
import {
  AGENT_CONVERSATIONS_QUERY_KEY,
  agentConversationsQueryOptions,
  isChatConversation,
} from "../utils/agent-conversations-query.util";
import { toChatConversationSummary } from "../utils/chat-conversation.util";

export const useChatConversations = (flowVersionId: string | undefined) =>
  useQuery({
    ...agentConversationsQueryOptions(flowVersionId as string),
    enabled: Boolean(flowVersionId),
    select: (response) => response.data.filter(isChatConversation).map(toChatConversationSummary),
  });

export const useChatConversationMessages = (conversationId: string | undefined) =>
  useQuery({
    queryKey: [AGENT_CONVERSATIONS_QUERY_KEY, conversationId, "messages"],
    queryFn: () => getMessages(conversationId as string),
    enabled: Boolean(conversationId),
    select: (response) => response.data ?? [],
  });
