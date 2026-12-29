import { useQuery } from "@tanstack/react-query";

import { getMessages } from "../apis/voice-conversations.apis";
import { toChatConversationSummary } from "../utils/chat-conversation.util";
import {
  VOICE_CONVERSATIONS_QUERY_KEY,
  isChatConversation,
  voiceConversationsQueryOptions,
} from "../utils/voice-conversations-query.util";

export const useChatConversations = (flowVersionId: string | undefined) =>
  useQuery({
    ...voiceConversationsQueryOptions(flowVersionId as string),
    enabled: Boolean(flowVersionId),
    select: (response) => response.data.filter(isChatConversation).map(toChatConversationSummary),
  });

export const useChatConversationMessages = (conversationId: string | undefined) =>
  useQuery({
    queryKey: [VOICE_CONVERSATIONS_QUERY_KEY, conversationId, "messages"],
    queryFn: () => getMessages(conversationId as string),
    enabled: Boolean(conversationId),
    select: (response) => response.data ?? [],
  });
