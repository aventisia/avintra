/* eslint-disable @typescript-eslint/no-explicit-any */
import { ChatModelAdapter, ThreadMessage, ThreadUserMessagePart } from "@assistant-ui/react";

import {
  type ChatDestination,
  streamApprovalDecisions,
  streamChatCompletion,
} from "../apis/streaming-chat-apis";
import { isPendingApprovalPart } from "../lib/approval-parts";
import { trackBackgroundReply } from "../lib/background-replies";
import { createContentPartsBuilder } from "../lib/content-parts";
import {
  type DetachAwareStream,
  holdOpenWhenDetached,
  stopOnlySignal,
} from "../lib/detach-aware-stream";
import { readFollowUps, untilDone } from "../lib/release-at-done";
import { extractInlineSkillNames } from "../lib/skill-tokens";
import { LLMMessageType } from "../types/llm-message.type";

export type CreateAssistantUIModelAdapterParams = {
  flowVersionId?: string;
  /** Reads the agent to run on each send, when it is only known once the conversation has loaded. */
  getFlowVersionId?: () => string | undefined;
  // Accepts the lazy getter instead of a static string
  getConversationId: (allocateIfMissing: boolean) => Promise<string | undefined>;
  /** Runs before the request is made; a rejection blocks the send and shows its error. */
  prepare?: () => Promise<void>;
  onRequestComplete?: () => void;
  onSuggestionsUpdate?: (actions: string[]) => void;
  /** Ends the run at the done frame and delivers later follow-up suggestions through onSuggestionsUpdate. */
  releaseRunAtDone?: boolean;
  /** Called for every streamed text delta so observers can synthesize speech incrementally. */
  onTextDelta?: (delta: string) => void;
  /** Called once with the turn's full assistant text when a fresh run finishes streaming. */
  onTextComplete?: (text: string) => void;
  /** Called once when a run starts (VoiceAgent session start). */
  onRunStart?: () => void;
  /** Called once when the turn's first frame arrives, whatever its type. */
  onReplyStart?: () => void;
  /** Called for every streamed tool-call frame (VoiceAgent cue trigger). */
  onToolCallFrame?: () => void;
  /** Called when a voice frame carries `metadata.sfx` (deployed config source). */
  onSfxConfig?: (sfx: Record<string, unknown>) => void;
  /** Called once per run when streaming settles (success, error, or abort). */
  onRunFinished?: () => void;
  /** When true, the conversation is kept in-memory only (Studio test panel). */
  isTempChat?: boolean;
  /**
   * Extra request headers for both stream calls (e.g. Studio space scoping
   * headers). Workspace omits this; Studio passes its space-header getter.
   */
  getExtraHeaders?: () => Record<string, string>;
  /** The model picked for this turn; absent falls back to the flow's node config. */
  getModelSelection?: () => ChatModelSelection | null;
  /** Read on every send; keeps the variables of this chat's Python runs. */
  getKeepVariables?: () => boolean;
  /** Pages the landing chat may send the user to, read on every send. */
  getDestinations?: () => readonly ChatDestination[];
  /**
   * Given the user turns before this run, returns how many stored turns the
   * server keeps; less than it holds means a regenerate or edit replaces the rest.
   */
  getKeepUserTurns?: (priorUserTurns: number) => number | undefined;
  /** Connector entries to send for this turn, read on every send from the message. */
  getConnectorTurn?: (
    text: string,
  ) => { connectorIds: string[]; mentionedConnectorIds: string[] } | undefined;
};

/** The model picked for a turn. Credentials are resolved server-side. */
export type ChatModelSelection = {
  provider: string;
  model: string;
  credentialName?: string;
  reasoningEffort?: "low" | "medium" | "high";
  webSearch?: boolean;
};

/**
 * Translates rich UI message state into a plain string log.
 */
const toMessageText = (
  content: readonly ThreadUserMessagePart[] | ThreadMessage["content"],
): string => {
  return content
    .map((part) => {
      // Reasoning/thinking traces are intentionally excluded so they are not
      // sent back to the LLM as conversation context.
      if (part.type === "text") return part.text;

      if (part.type === "tool-call") {
        const p = part as any;
        let contextText = `\n[Tool Call: ${p.toolName}]\nArgs: ${p.argsText || JSON.stringify(p.args || {})}\n`;
        if (p.result) {
          const resultStr = typeof p.result === "string" ? p.result : JSON.stringify(p.result);
          contextText += `\n[System Environment Response to ${p.toolName}]\nResult: ${resultStr}\n`;
        }
        return contextText;
      }
      return "";
    })
    .filter(Boolean)
    .join("\n");
};

/**
 * Formats the active thread into standard DTO messages.
 */
function mapThreadToLLMMessages(messages: readonly ThreadMessage[]): LLMMessageType[] {
  return messages
    .filter((msg) => msg.role === "user" || msg.role === "assistant" || msg.role === "system")
    .map((msg) => ({
      role: msg.role as LLMMessageType["role"],
      content: toMessageText(msg.content),
    }))
    .filter((msg) => msg.content.trim().length > 0);
}

/**
 * Extracts file references (data URLs) from a user message's image/file parts
 * so they can be forwarded to the LLM pipeline. Attachments travel on the
 * message as content parts (and under `attachments` after send), not as URL
 * fields, so both shapes are read.
 */
function extractFilesFromMessage(message: ThreadMessage | undefined): string[] {
  if (!message) return [];
  const files: string[] = [];
  const pushFilePart = (part: any) => {
    if (part?.type === "image" && typeof part.image === "string" && part.image)
      files.push(part.image);
    else if (part?.type === "file" && typeof part.data === "string" && part.data)
      files.push(part.data);
  };
  for (const part of (message as any).content ?? []) pushFilePart(part);
  for (const attachment of (message as any).attachments ?? []) {
    for (const part of attachment?.content ?? []) pushFilePart(part);
  }
  return files;
}

/**
 * Collects resolved tool-approval decisions from the last thread message.
 *
 * assistant-ui re-runs the model adapter after every approval in the batch is
 * answered and passes the updated assistant message last, which is how a
 * resumed turn is detected. Unresolved approvals (no `approved`, no
 * `resolution`) are ignored because the runtime only continues once the whole
 * batch is decided.
 */
function collectApprovalDecisions(message: ThreadMessage | undefined): ApprovalDecision[] {
  if (!message || message.role !== "assistant") return [];

  const decisions: ApprovalDecision[] = [];
  for (const part of message.content) {
    if (part.type !== "tool-call") continue;
    const approval = (part as any).approval as
      { approved?: boolean; resolution?: "cancelled" | "expired" } | undefined;
    if (!approval || approval.approved === undefined) continue;
    decisions.push({
      toolCallId: part.toolCallId,
      decision: approval.approved ? "approve" : "deny",
    });
  }
  return decisions;
}

/** A single resolved user decision collected from the thread state. */
type ApprovalDecision = {
  toolCallId: string;
  decision: "approve" | "deny";
};

/**
 * Streams the chat completion from the normalized llmpipeline endpoint and
 * emits incremental text deltas, tool calls, follow-ups, and the final result.
 *
 * The server (WorkspaceAPIs -> llmpipeline /chat/completions/normalized) sends
 * SSE frames of shape:
 *   { type: "delta",             output: "<partial text>" }
 *   { type: "tool_call",         output: { tool_call_id, content } }
 *   { type: "approval_required", output: { tool_call_id, name, args } }
 *   { type: "tools",             output: [ { action, ... } ] }
 *   { type: "followup",          output: [ "suggestion", ... ] }
 *   { type: "done",              output: "<final text>" }
 */
export const createAssistantUIModelAdapter = ({
  flowVersionId,
  getFlowVersionId,
  getConversationId,
  prepare,
  onRequestComplete,
  onSuggestionsUpdate,
  releaseRunAtDone = false,
  onTextDelta,
  onTextComplete,
  onRunStart,
  onReplyStart,
  onToolCallFrame,
  onSfxConfig,
  onRunFinished,
  isTempChat = false,
  getExtraHeaders,
  getModelSelection,
  getKeepVariables,
  getDestinations,
  getKeepUserTurns,
  getConnectorTurn,
}: CreateAssistantUIModelAdapterParams): ChatModelAdapter => {
  // Last conversation id observed in a frame. Temporary chats never allocate
  // one client-side, so this is the only handle that can resume their approvals.
  let lastServerConversationId: string | undefined;

  // Approval ids already submitted to the approvals endpoint. A single
  // assistant message can pause on several approval batches in sequence (a
  // gated tool runs, the model then calls another gated tool), and
  // assistant-ui keeps every resolved approval on the message, so a later
  // resume reports the earlier decisions too. Resubmitting a consumed decision
  // is rejected by the server, so only send each one once.
  const submittedApprovalIds = new Set<string>();
  let latestRunId = 0;

  return {
    async *run(options) {
      const runId = ++latestRunId;
      onRunStart?.();
      // Resolved per send: a Home thread learns its agent when the conversation loads.
      const turnFlowVersionId = getFlowVersionId?.() ?? flowVersionId;
      // Persisted chats own their history server-side (checkpoint + DB); only
      // temporary chats rely on the client sending the prior turns.
      const allMessagesExceptLast = options.messages.slice(0, -1);
      const threadMessages = isTempChat ? mapThreadToLLMMessages(allMessagesExceptLast) : [];

      const lastMessage = options.messages[options.messages.length - 1];

      // Continuation runs (approvals answered / tool results added) reuse the
      // same assistant message, which the runtime passes separately from the
      // conversation history.
      const currentAssistantMessage = options.unstable_getMessage?.();

      // A run whose assistant message carries resolved approvals is the
      // continuation of a paused turn: resume it instead of starting a new
      // user turn. Only decisions the server has not already consumed are
      // submitted, since earlier batches stay on the message as decided.
      const resolvedApprovalDecisions = collectApprovalDecisions(currentAssistantMessage);
      const isApprovalResume = resolvedApprovalDecisions.length > 0;
      if (!isApprovalResume) submittedApprovalIds.clear();
      const approvalDecisions = resolvedApprovalDecisions.filter(
        (decision) => !submittedApprovalIds.has(decision.toolCallId),
      );

      // Tool-call frames for these ids are the executed approval actions. The
      // approval card already occupies the toolCallId in this message, so the
      // duplicate result part is skipped (the model summarizes the outcome).
      const approvalToolCallIds = new Set<string>();
      for (const part of currentAssistantMessage?.content ?? []) {
        if (part.type === "tool-call" && part.approval) {
          approvalToolCallIds.add(part.toolCallId);
        }
      }

      const userInputText = lastMessage ? toMessageText(lastMessage.content) : "";
      const files = extractFilesFromMessage(lastMessage);

      // Lazily allocate a conversation id (persisted Assist mode only). Resumes
      // reuse the id the paused turn was started with.
      const conversationId = isApprovalResume
        ? (lastServerConversationId ?? (await getConversationId(false)))
        : await getConversationId(!isTempChat);

      // A resume needs the exact conversation whose pause is being decided.
      // Without it (e.g. a temporary chat reloaded before its first frame)
      // there is nothing to POST against, so explain and end the run instead
      // of firing the approvals request with an empty id. The server clears
      // its stale pause when the next message arrives.
      if (isApprovalResume && !conversationId) {
        yield {
          content: [
            ...((currentAssistantMessage?.content ?? []).map((part) => ({ ...part })) as any[]),
            {
              type: "text",
              text: "This paused request could not be resumed because its conversation is no longer available. Please send the request again.",
            },
          ],
        };
        return;
      }

      // Shared frame → content-parts builder (also used to rehydrate history).
      // Approval ids already on the message are skipped so a resume does not
      // duplicate the paused card with the executed call's result frame.
      const builder = createContentPartsBuilder({
        skipToolCallIds: approvalToolCallIds,
      });
      let lastYieldedSnapshot = "";

      // Yield the current content parts so @assistant-ui/react re-renders the
      // assistant message incrementally while the SSE stream is still open.
      const maybeYield = function* () {
        const currentSnapshot = JSON.stringify(builder.parts);
        if (currentSnapshot === lastYieldedSnapshot) return;
        lastYieldedSnapshot = currentSnapshot;
        yield { content: builder.parts.map((part) => ({ ...part })) as any[] };
      };

      let streamEnd: Promise<void> | null = null;
      let detachAware: DetachAwareStream | null = null;
      const holdOpen = (source: AsyncGenerator<string>) => {
        detachAware = holdOpenWhenDetached(source, options.abortSignal);
        return detachAware.frames;
      };
      const releaseAtDone = (frames: AsyncGenerator<string>) =>
        releaseRunAtDone
          ? untilDone(frames, (rest) => {
              streamEnd = readFollowUps(rest).then((suggestions) => {
                if (suggestions && runId === latestRunId) onSuggestionsUpdate?.(suggestions);
              });
            })
          : frames;
      // IMPORTANT NOTE: the server saves the reply's files only after its stream
      // closes, so turn-end refreshes wait for a released stream to finish.
      const afterStreamEnd = (callback: () => void) => {
        if (streamEnd) void streamEnd.then(callback);
        else callback();
      };

      // Processes normalized SSE frames into the assistant message content.
      // Shared by regular completions and approval resumes.
      async function* processFrames(frames: AsyncGenerator<string>) {
        let hasReplyStarted = false;
        for await (const rawPayload of frames) {
          if (!hasReplyStarted) {
            hasReplyStarted = true;
            onReplyStart?.();
          }
          let frame: any;
          try {
            frame = JSON.parse(rawPayload);
          } catch {
            continue;
          }

          // Keep the server-allocated conversation id (temporary chats never
          // allocate one client-side) so a paused approval can be resumed.
          if (typeof frame?.conversation_id === "string" && frame.conversation_id) {
            lastServerConversationId = frame.conversation_id;
          }

          // Follow-up suggestions are transport-level, not message content.
          if (frame?.type === "followup" && Array.isArray(frame.output)) {
            onSuggestionsUpdate?.(frame.output as string[]);
          }

          if (frame?.type === "delta" && typeof frame.output === "string" && frame.output) {
            onTextDelta?.(frame.output);
          }

          if (frame?.type === "tool_call") {
            onToolCallFrame?.();
          }

          const sfxMetadata = (frame as { metadata?: { sfx?: unknown } } | undefined)?.metadata
            ?.sfx;
          if (sfxMetadata && typeof sfxMetadata === "object") {
            onSfxConfig?.(sfxMetadata as Record<string, unknown>);
          }

          builder.apply(frame);
          yield* maybeYield();
        }
      }

      try {
        await prepare?.();
        if (isApprovalResume) {
          // Every resolved approval was already sent (a stray continuation):
          // keep the paused turn as-is instead of resuming with no decisions,
          // which the server would treat as a full denial.
          if (approvalDecisions.length === 0) return;
          for (const decision of approvalDecisions) {
            submittedApprovalIds.add(decision.toolCallId);
          }
          yield* processFrames(
            releaseAtDone(
              holdOpen(
                streamApprovalDecisions(
                  {
                    flowVersionId: turnFlowVersionId,
                    conversationId: conversationId ?? "",
                    isTempChat,
                    decisions: approvalDecisions,
                  },
                  stopOnlySignal(options.abortSignal),
                  getExtraHeaders?.(),
                ),
              ),
            ),
          );
        } else {
          const modelSelection = getModelSelection?.();
          const connectorTurn = getConnectorTurn?.(userInputText);
          yield* processFrames(
            releaseAtDone(
              holdOpen(
                streamChatCompletion(
                  {
                    flowVersionId: turnFlowVersionId,
                    conversationId: conversationId || null,
                    threadMessages,
                    userInput: userInputText,
                    buildBlueprint: options.runConfig?.custom?.buildBlueprint as string | undefined,
                    files: files.length > 0 ? files : undefined,
                    isTempChat,
                    modelProvider: modelSelection?.provider,
                    modelId: modelSelection?.model,
                    credentialName: modelSelection?.credentialName,
                    reasoningEffort: modelSelection?.reasoningEffort,
                    webSearch: modelSelection?.webSearch,
                    keepVariables: getKeepVariables?.(),
                    destinations: getDestinations?.(),
                    keepUserTurns: getKeepUserTurns?.(
                      options.messages.filter((message) => message.role === "user").length - 1,
                    ),
                    skillNames: extractInlineSkillNames(userInputText),
                    connectorIds: connectorTurn?.connectorIds,
                    mentionedConnectorIds: connectorTurn?.mentionedConnectorIds,
                  },
                  stopOnlySignal(options.abortSignal),
                  getExtraHeaders?.(),
                ),
              ),
            ),
          );
          const fullText = builder.parts
            .filter((part) => (part as { type?: string }).type === "text")
            .map((part) => (part as { text?: string }).text ?? "")
            .join("");
          afterStreamEnd(() => onTextComplete?.(fullText));
        }

        // Ensure at least a placeholder is rendered.
        if (builder.isEmpty()) {
          builder.pushText("Workflow completed successfully.");
        }

        // Unresolved approvals must leave the message in "requires-action": the
        // runtime only accepts approval responses (and auto-continues once the
        // whole batch is decided) from that state.
        if (builder.hasPendingApproval()) {
          yield {
            content: builder.parts as any[],
            status: { type: "requires-action", reason: "tool-calls" },
          };
        } else {
          yield { content: builder.parts as any[] };
        }
        onRequestComplete?.();
      } catch (error) {
        console.error("Streaming chat error:", error);
        // Keep everything already streamed (text, reasoning, tool cards) —
        // replacing the message with only the error would hide the turn's
        // context. Gates still undecided can no longer be resumed (the stream
        // died), so mark them "expired": the card drops its buttons, the
        // coordinator unregisters it, and the message finishes instead of
        // sitting in "requires-action" forever.
        for (const part of builder.parts) {
          if (isPendingApprovalPart(part)) {
            part.approval = { ...part.approval, resolution: "expired" };
          }
        }
        const note =
          error instanceof Error ? error.message : "An error occurred during the chat request.";
        if (builder.isEmpty()) {
          builder.pushText(note);
        } else {
          builder.pushText(`\n\n${note}`);
        }
        yield { content: builder.parts.map((part) => ({ ...part })) as any[] };
      } finally {
        // IMPORTANT NOTE: navigating within the app detaches the run but must not end the turn; the server still saves the reply while the stream is drained. Closing or reloading the tab still cancels it.
        const backgroundReply =
          (detachAware as DetachAwareStream | null)?.drainIfDetached() ?? null;
        if (backgroundReply && conversationId && !isTempChat)
          trackBackgroundReply(conversationId, backgroundReply);
        streamEnd ??= backgroundReply;
        afterStreamEnd(() => onRunFinished?.());
      }
    },
  };
};
