import { type ConversationMessageLike } from "@avplatform/assistant-chat/conversation-messages";

import {
  type ChatAutomation,
  type ChatAutomationRun,
  type ChatAutomationRunFile,
} from "./chat-automation.type.ee";

/** A file stored for a conversation, as the Workspace API returns it. */
export type ChatStoredArtifact = {
  id: string;
  conversationId: string;
  name: string;
  contentType: string;
  sizeBytes: number;
  blobPath: string;
  versionNumber: number;
  origin: "Generated" | "Uploaded";
};

export type ChatArtifactInsert = {
  conversationId: string;
  name: string;
  contentType: string;
  sizeBytes: number;
  blobPath: string;
  sourceArtifact: null;
  origin: "Generated" | "Uploaded";
};

/** What a chat session needs from the app that hosts it. */
export type ChatSessionHost = {
  createConversation: (
    flowVersionId?: string,
  ) => Promise<{ id: string; flowVersionId?: string | null }>;
  getMessages: (conversationId: string) => Promise<readonly ConversationMessageLike[]>;
  setMessageFeedback: (
    conversationId: string,
    userTurn: number,
    rating: "positive" | "negative",
  ) => Promise<unknown>;
  /** Scoping headers for the chat stream, read on every send. */
  getHeaders: () => Record<string, string>;
  artifacts: {
    list: (conversationId: string) => Promise<readonly ChatStoredArtifact[]>;
    get: (id: string) => Promise<ChatStoredArtifact>;
    create: (artifact: ChatArtifactInsert) => Promise<ChatStoredArtifact>;
    slideCount: (id: string) => Promise<number>;
    slide: (id: string, number: number) => Promise<Blob>;
  };
  automations: {
    list: (conversationId: string) => Promise<readonly ChatAutomation[]>;
    run: (id: string) => Promise<ChatAutomationRun>;
    runFile: (id: string, outputName: string) => Promise<ChatAutomationRunFile>;
  };
};
