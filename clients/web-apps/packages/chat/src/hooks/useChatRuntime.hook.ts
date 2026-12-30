import {
  type ChatModelAdapter,
  type ChatModelRunResult,
  type FeedbackAdapter,
  type ThreadMessageLike,
  useLocalRuntime,
} from "@assistant-ui/react";
import {
  type ChatDestination,
  type ChatModelSelection,
  backgroundReplyEnd,
  createAssistantUIModelAdapter,
} from "@avplatform/assistant-chat";
import { toast } from "@avplatform/ui/sonner";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { type ChatMention } from "../components/ChatMentionMenu";
import { CHAT_FILES_QUERY_KEY } from "../constants/chat-query-keys.constant";
import { type ChatSessionHost } from "../types/chat-session-host.type";
import { withAttachmentText } from "../utils/attachment-text.util";
import { createChatAttachmentAdapter } from "../utils/chat-attachment-adapter.util";
import { createConversationHistoryAdapter } from "../utils/conversation-history.util";
import { createConversationIdAllocator } from "../utils/conversation-id-allocator.util";
import { withMentionedFiles } from "../utils/mentioned-files.util";

export type ChatRuntimeEvents = {
  /** The first frame of a reply arrived. */
  onReplyStart?: () => void;
  onTextDelta?: (delta: string) => void;
  /** Receives each finished reply's full text. */
  onReplyComplete?: (text: string) => void;
  onRunFinished?: () => void;
  onRequestComplete?: () => void;
};

export type ChatRuntimeInput = {
  host: ChatSessionHost;
  conversationId?: string;
  /** The agent this thread runs on, if any. */
  flowVersionId?: string;
  /** A temporary chat sends its earlier turns with each message and is never saved. */
  isTemporary?: boolean;
  /** Runs before each send; a rejection blocks the request and renders its error. */
  prepare?: () => Promise<void>;
  /** Shown from the start of a chat that has no stored history. */
  initialMessages?: readonly ThreadMessageLike[];
  onConversationCreated?: (conversationId: string, flowVersionId?: string | null) => void;
  onConversationMissing?: () => void;
  /** Read on every send; null lets the server pick the tenant's default model. */
  getModelSelection?: () => ChatModelSelection | null;
  /** Read on every send; keeps the variables of this chat's Python runs. */
  getKeepVariables?: () => boolean;
  /** Pages the assistant may send the user to, read on every send. */
  getDestinations?: () => readonly ChatDestination[];
  /** Files the user can `@`-mention, read on every send. */
  getMentions?: () => readonly ChatMention[];
  /** Connector catalog entries for this turn, read on every send. */
  getConnectorTurn?: (
    text: string,
  ) => { connectorIds: string[]; mentionedConnectorIds: string[] } | undefined;
  /** Receives the suggested next messages for the latest reply; an empty list clears them. */
  onSuggestions?: (suggestions: readonly string[]) => void;
  /** Blocks sends while set: the run ends with this notice instead of reaching the server. */
  sendBlockedNotice?: string;
  events?: ChatRuntimeEvents;
};

const NO_DESTINATIONS: readonly ChatDestination[] = [];
const NO_MENTIONS: readonly ChatMention[] = [];

/**
 * Builds the runtime for one chat thread: replies stream from the landing chat,
 * the conversation is created on the first send, an existing one loads its
 * history, and images, PDFs and text files can be attached.
 */
export const useChatRuntime = ({
  host,
  conversationId,
  flowVersionId,
  isTemporary = false,
  prepare,
  initialMessages,
  onConversationCreated,
  onConversationMissing,
  getModelSelection,
  getKeepVariables,
  getDestinations,
  getMentions,
  getConnectorTurn,
  onSuggestions,
  sendBlockedNotice,
  events,
}: ChatRuntimeInput) => {
  const queryClient = useQueryClient();
  const isMountedRef = useRef(false);
  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  // IMPORTANT NOTE: the adapters are built once, so everything they read per send goes through refs.
  const latest = useRef({
    host,
    flowVersionId,
    isTemporary,
    prepare,
    sendBlockedNotice,
    getModelSelection,
    getKeepVariables,
    getDestinations,
    getMentions,
    getConnectorTurn,
    onSuggestions,
    onConversationCreated,
    onConversationMissing,
    events,
  });
  latest.current = {
    host,
    flowVersionId,
    isTemporary,
    prepare,
    sendBlockedNotice,
    getModelSelection,
    getKeepVariables,
    getDestinations,
    getMentions,
    getConnectorTurn,
    onSuggestions,
    onConversationCreated,
    onConversationMissing,
    events,
  };

  // User turns the server holds; a run that starts from fewer is a regenerate or edit.
  const storedUserTurnsRef = useRef(0);
  const getKeepUserTurns = (priorUserTurns: number) => {
    const keep = priorUserTurns < storedUserTurnsRef.current ? priorUserTurns : undefined;
    storedUserTurnsRef.current = priorUserTurns + 1;
    return keep;
  };

  const createdFlowVersionIdRef = useRef<string | null | undefined>(undefined);

  const [getConversationId] = useState(() =>
    createConversationIdAllocator({
      conversationId,
      createConversation: async () => {
        const created = await latest.current.host.createConversation(latest.current.flowVersionId);
        createdFlowVersionIdRef.current = created.flowVersionId;
        return created.id;
      },
      onConversationCreated: (createdId) => {
        if (isMountedRef.current)
          latest.current.onConversationCreated?.(createdId, createdFlowVersionIdRef.current);
      },
    }),
  );

  const [adapter] = useState<ChatModelAdapter>(() => {
    const suggest = (suggestions: readonly string[]) => latest.current.onSuggestions?.(suggestions);
    const base = withMentionedFiles(
      withAttachmentText(
        createAssistantUIModelAdapter({
          getFlowVersionId: () => latest.current.flowVersionId,
          getConversationId,
          prepare: () => latest.current.prepare?.() ?? Promise.resolve(),
          isTempChat: isTemporary,
          getExtraHeaders: () => latest.current.host.getHeaders(),
          getModelSelection: () => latest.current.getModelSelection?.() ?? null,
          getKeepVariables: () => latest.current.getKeepVariables?.() ?? false,
          getDestinations: () => latest.current.getDestinations?.() ?? NO_DESTINATIONS,
          getConnectorTurn: (text) => latest.current.getConnectorTurn?.(text),
          getKeepUserTurns: isTemporary ? undefined : getKeepUserTurns,
          onReplyStart: () => latest.current.events?.onReplyStart?.(),
          onTextDelta: (delta) => latest.current.events?.onTextDelta?.(delta),
          onTextComplete: (text) => latest.current.events?.onReplyComplete?.(text),
          onRequestComplete: () => latest.current.events?.onRequestComplete?.(),
          releaseRunAtDone: true,
          onSuggestionsUpdate: suggest,
          onRunStart: () => suggest([]),
          onRunFinished: () => latest.current.events?.onRunFinished?.(),
        }),
      ),
      {
        getMentions: () => latest.current.getMentions?.() ?? NO_MENTIONS,
        loadFile: async (id) => {
          const file = await latest.current.host.artifacts.get(id);
          return { name: file.name, contentType: file.contentType, dataUrl: file.blobPath };
        },
        onLoadFailed: (name) => toast.error(`Couldn't read ${name}; sent without it`),
      },
    );
    // IMPORTANT NOTE: the composer stays live while the thread resolves its agent, so a blocked send ends here with a notice instead of firing on the wrong agent.
    return {
      ...base,
      run: async function* (options) {
        const notice = latest.current.sendBlockedNotice;
        if (notice) {
          yield { content: [{ type: "text" as const, text: notice }] } as ChatModelRunResult;
          return;
        }
        const result = base.run(options);
        if (Symbol.asyncIterator in result) yield* result as AsyncGenerator<ChatModelRunResult>;
        else yield result;
      },
    };
  });

  const [attachments] = useState(() =>
    createChatAttachmentAdapter({
      saveOriginal: async (file) => {
        if (latest.current.isTemporary) return;
        const savedConversationId = await getConversationId(true);
        if (!savedConversationId) throw new Error("No conversation to keep the file in");
        await latest.current.host.artifacts.create({
          conversationId: savedConversationId,
          name: file.name,
          contentType: file.contentType,
          sizeBytes: file.sizeBytes,
          blobPath: file.dataUrl,
          sourceArtifact: null,
          origin: "Uploaded",
        });
        void queryClient.invalidateQueries({ queryKey: CHAT_FILES_QUERY_KEY });
      },
      onSaveFailed: (name) => toast.warning(`Couldn't keep ${name} in this chat`),
    }),
  );

  const [history] = useState(() =>
    conversationId
      ? createConversationHistoryAdapter(conversationId, async (id) => {
          try {
            // IMPORTANT NOTE: a reply left running by navigating away is still being written; sends wait for this load, so none can start a second turn on top of it.
            await backgroundReplyEnd(id);
            const messages = await latest.current.host.getMessages(id);
            storedUserTurnsRef.current = messages.filter(
              (message) => message.role.toLowerCase() === "user",
            ).length;
            return messages;
          } catch {
            toast.error("Couldn't open that chat");
            latest.current.onConversationMissing?.();
            return [];
          }
        })
      : undefined,
  );

  const runtimeRef = useRef<ReturnType<typeof useLocalRuntime>>();
  const [feedback] = useState<FeedbackAdapter>(() => ({
    submit: ({ message, type }) => {
      if (latest.current.isTemporary) return;
      const messages = runtimeRef.current?.thread.getState().messages ?? [];
      const index = messages.findIndex((candidate) => candidate.id === message.id);
      const userTurn = messages.slice(0, index).filter((m) => m.role === "user").length - 1;
      void getConversationId(false)
        .then((id) => {
          if (!id || userTurn < 0) throw new Error("No stored reply to rate");
          return latest.current.host.setMessageFeedback(id, userTurn, type);
        })
        .catch(() => toast.error("Couldn't save your feedback"));
    },
  }));

  const runtime = useLocalRuntime(adapter, {
    initialMessages,
    adapters: { ...(history ? { history } : {}), attachments, feedback },
  });
  runtimeRef.current = runtime;
  return runtime;
};
