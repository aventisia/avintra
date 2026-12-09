import {
  HOME_CHAT_AGENT_PARAM,
  HOME_CHAT_CONVERSATION_ROUTE,
} from "../constants/home-chat.constant";

const FLOW_VERSION_ID_PATTERN =
  /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

/** The URL's agent binding, or undefined when it is missing, blank or not a flow-version id. */
export const parseHomeChatAgentParam = (value: string | null | undefined) => {
  const trimmed = value?.trim();
  return trimmed && FLOW_VERSION_ID_PATTERN.test(trimmed) ? trimmed : undefined;
};

/** The agent a Home thread runs on: the stored conversation's agent wins once it loads, else the URL's. */
export const resolveHomeChatFlowVersionId = (
  storedFlowVersionId: string | null | undefined,
  hasStoredConversation: boolean,
  urlFlowVersionId?: string,
) => (hasStoredConversation ? (storedFlowVersionId ?? undefined) : urlFlowVersionId);

/** The Home link of a chat, carrying its agent so opening it restores the locked composer. */
export const homeChatConversationHref = (id: string, flowVersionId?: string | null) =>
  `${HOME_CHAT_CONVERSATION_ROUTE}/${id}${
    flowVersionId ? `?${HOME_CHAT_AGENT_PARAM}=${encodeURIComponent(flowVersionId)}` : ""
  }`;
