import { useUserSessionStore } from "@avplatform/ui/stores";
import { useState } from "react";

import { isKeepingVariables, saveKeepingVariables } from "../utils/home-chat-keep-variables.util";

const UNSAVED_CHAT = "";

/** The "Keep my variables" switch of the open chat; a new chat starts with it off. */
export const useKeepVariables = (conversationId?: string) => {
  const tenantId = useUserSessionStore((state) => state.userSession?.tenantId ?? "");
  const userEmail = useUserSessionStore((state) => state.userSession?.email ?? "");
  const [choices, setChoices] = useState<Record<string, boolean>>({});
  const chatKey = conversationId ?? UNSAVED_CHAT;
  const keepVariables = choices[chatKey] ?? isKeepingVariables(tenantId, userEmail, conversationId);

  const setKeepVariables = (next: boolean) => {
    setChoices((current) => ({ ...current, [chatKey]: next }));
    if (conversationId) saveKeepingVariables(tenantId, userEmail, conversationId, next);
  };

  const keepForCreatedChat = (createdId: string) => {
    if (!keepVariables) return;
    saveKeepingVariables(tenantId, userEmail, createdId, true);
    setChoices((current) => ({ ...current, [createdId]: true, [UNSAVED_CHAT]: false }));
  };

  return { keepVariables, setKeepVariables, keepForCreatedChat };
};
