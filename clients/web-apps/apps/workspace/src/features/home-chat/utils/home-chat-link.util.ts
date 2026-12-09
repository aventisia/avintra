import {
  HOME_CHAT_AGENT_PARAM,
  HOME_CHAT_CONVERSATION_ROUTE,
} from "../constants/home-chat.constant";

/** The Home link of a chat, carrying its agent so opening it restores the locked composer. */
export const homeChatConversationHref = (id: string, flowVersionId?: string | null) =>
  `${HOME_CHAT_CONVERSATION_ROUTE}/${id}${
    flowVersionId ? `?${HOME_CHAT_AGENT_PARAM}=${encodeURIComponent(flowVersionId)}` : ""
  }`;
