import { createContext } from "react";

/** Starts a fresh consent for a connection the provider revoked or expired. */
export type ChatReconnectHandler = (credentialId: string) => void | Promise<void>;

export const ChatReconnectContext = createContext<ChatReconnectHandler | null>(null);
