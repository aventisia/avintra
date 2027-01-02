import { type ComponentType, createContext } from "react";

import { type ChatBuildResult } from "../utils/chat-intent.util";

/** What a chat that can create automations adds to its Blueprint cards. */
export type ChatBuildHost = {
  /** Whether a Blueprint gets a Create button; the server decides again on the click. */
  canCreate: boolean;
  /** Why there is no button, shown in its place. */
  notice?: string;
  /** What the app shows for a created automation: what is left to set up and where to open it. */
  Result: ComponentType<{ result: ChatBuildResult }>;
};

/** Provided only by chats where Create works; every other surface leaves Blueprints as plans. */
export const ChatBuildContext = createContext<ChatBuildHost | null>(null);
