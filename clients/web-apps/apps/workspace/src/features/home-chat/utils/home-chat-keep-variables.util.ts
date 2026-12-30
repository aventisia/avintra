const STORAGE_PREFIX = "home-chat-keep-variables:";
const MAX_REMEMBERED_CHATS = 200;

const storageKey = (tenantId: string, userEmail: string) =>
  `${STORAGE_PREFIX}${tenantId}:${userEmail || "anonymous"}`;

const readChatIds = (tenantId: string, userEmail: string): string[] => {
  try {
    const saved: unknown = JSON.parse(
      window.localStorage.getItem(storageKey(tenantId, userEmail)) ?? "[]",
    );
    return Array.isArray(saved) ? saved.filter((id) => typeof id === "string") : [];
  } catch {
    return [];
  }
};

/** Whether "Keep my variables" is on for a saved chat in this browser. */
export const isKeepingVariables = (tenantId: string, userEmail: string, conversationId?: string) =>
  !!conversationId && readChatIds(tenantId, userEmail).includes(conversationId);

/** Remembers a chat's "Keep my variables" switch in this browser; best-effort only. */
export const saveKeepingVariables = (
  tenantId: string,
  userEmail: string,
  conversationId: string,
  keep: boolean,
) => {
  const others = readChatIds(tenantId, userEmail).filter((id) => id !== conversationId);
  const chatIds = keep ? [...others, conversationId].slice(-MAX_REMEMBERED_CHATS) : others;
  try {
    window.localStorage.setItem(storageKey(tenantId, userEmail), JSON.stringify(chatIds));
  } catch {
    // IMPORTANT NOTE: localStorage writes are best-effort; quota or private-mode failures must not block the switch.
  }
};
