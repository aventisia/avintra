import { useLocation } from "react-router-dom";

export const AGENT_CONVERSATIONS_PATH = "/agent-conversations";

export const useIsAgentConversationsRoute = (): boolean =>
  useLocation().pathname.endsWith(AGENT_CONVERSATIONS_PATH);
