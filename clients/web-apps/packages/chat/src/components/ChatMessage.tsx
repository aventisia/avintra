import {
  ActionBarPrimitive,
  AuiIf,
  BranchPickerPrimitive,
  ComposerPrimitive,
  ErrorPrimitive,
  MessagePrimitive,
  type PartState,
  useAui,
  useAuiState,
} from "@assistant-ui/react";
import { type ChatSource, ThinkingIndicator } from "@avplatform/assistant-chat";
import { splitInlineSkillTokens } from "@avplatform/assistant-chat/skill-tokens";
import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import {
  ArrowClockwiseIcon,
  CaretLeftIcon,
  CaretRightIcon,
  CheckIcon,
  CopyIcon,
  PencilSimpleIcon,
  SpeakerHighIcon,
  StopIcon,
  ThumbsDownIcon,
  ThumbsUpIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import { useContext } from "react";

import { ChatBuildContext } from "../constants/chat-build.constant";
import { ChatFileContext } from "../constants/chat-file.constant";
import { ChatThreadMountedAtContext } from "../constants/chat-thread-mounted-at.constant";
import { useReadAloud } from "../hooks/useReadAloud.hook";
import { linkCitations } from "../utils/chat-citations.util";
import {
  chatFileSize,
  findChatFile,
  textAfterChatFile,
  textBeforeChatFile,
} from "../utils/chat-file.util";
import {
  CREATE_AUTOMATION_TOOL_NAME,
  NAVIGATE_TOOL_NAME,
  parseBuildResult,
} from "../utils/chat-intent.util";
import { formatMessageTime } from "../utils/message-time.util";
import { toSpeechText } from "../utils/speech-text.util";
import { ChatActivity, ChatReasoningStep, ChatSkillStep, ChatToolStep } from "./ChatActivity";
import { ChatApproval, ChatApprovalBulkBar } from "./ChatApproval";
import { ChatAttachment } from "./ChatAttachment";
import { ChatDestination } from "./ChatDestination";
import { ChatFileCard } from "./ChatFileCard";
import { ChatIconButton } from "./ChatIconButton";
import { ChatMarkdown } from "./ChatMarkdown";
import { ChatReconnect } from "./ChatReconnect";
import { ChatSandboxFiles } from "./ChatSandboxFiles";
import { ChatSkillToken } from "./ChatSkillToken";
import { ChatSources } from "./ChatSources";

const useMessageEntranceClass = () => {
  const mountedAt = useContext(ChatThreadMountedAtContext);
  const isFresh = useAuiState((s) => s.message.createdAt.getTime() >= mountedAt);
  return isFresh
    ? "animate-in fade-in slide-in-from-bottom-2 duration-300 ease-out motion-reduce:animate-none"
    : undefined;
};

const ACTIVITY = ["group-activity"] as const;

const reconnectOf = (part: PartState) => {
  const reconnect = part as { reconnectCredentialId?: string; reconnectCredentialScope?: string };
  if (!reconnect.reconnectCredentialId) return null;
  return {
    credentialId: reconnect.reconnectCredentialId,
    canReconnect: reconnect.reconnectCredentialScope === "User",
  };
};

const buildResultOf = (part: PartState) =>
  part.type === "tool-call" && part.toolName === CREATE_AUTOMATION_TOOL_NAME
    ? parseBuildResult(part.result)
    : null;

const groupActivity = (part: PartState) =>
  part.type === "reasoning" ||
  (part.type === "data" && part.name === "skill") ||
  (part.type === "tool-call" &&
    !part.approval &&
    part.toolName !== NAVIGATE_TOOL_NAME &&
    !buildResultOf(part) &&
    !reconnectOf(part))
    ? ACTIVITY
    : null;

const skillPart = (data: unknown): { name: string; source?: "typed" | "automatic" } => {
  const value = data as { name?: unknown; source?: unknown } | null;
  return {
    name: String(value?.name ?? ""),
    source: value?.source === "typed" || value?.source === "automatic" ? value.source : undefined,
  };
};

type ChatAgentIdentity = { name?: unknown };

type ChatHandoverData = {
  phase?: string;
  from?: ChatAgentIdentity | null;
  to?: ChatAgentIdentity | null;
};

const agentName = (agent: ChatAgentIdentity | null | undefined) => String(agent?.name ?? "");

const ChatAgentLabel = ({ agent }: { agent: unknown }) => {
  const name = agentName(agent as ChatAgentIdentity | null);
  if (!name) return null;
  return (
    <div className="mt-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
      {name}
    </div>
  );
};

const ChatHandoverDivider = ({ handover }: { handover: ChatHandoverData }) => {
  const from = agentName(handover.from) || "Agent";
  const to = agentName(handover.to) || "manager";
  const failed = handover.phase === "failed";
  return (
    <div
      role={failed ? "alert" : "status"}
      className={cn(
        "my-2 flex items-center gap-2 text-2xs uppercase tracking-wide",
        failed ? "text-danger-text" : "text-muted-foreground",
      )}
    >
      <span aria-hidden="true" className="h-px flex-1 bg-line" />
      <span>
        {failed ? `Handover to ${to} failed; ${from} continues` : `${from} handed over to ${to}`}
      </span>
      <span aria-hidden="true" className="h-px flex-1 bg-line" />
    </div>
  );
};

const useHasText = () =>
  useAuiState((s) =>
    s.message.content.some((part) => part.type === "text" && part.text.trim() !== ""),
  );

const MessageCopy = () => (
  <ActionBarPrimitive.Copy asChild>
    <ChatIconButton label="Copy">
      <AuiIf condition={(s) => s.message.isCopied}>
        <CheckIcon className="text-ok" />
      </AuiIf>
      <AuiIf condition={(s) => !s.message.isCopied}>
        <CopyIcon />
      </AuiIf>
    </ChatIconButton>
  </ActionBarPrimitive.Copy>
);

const MessageReadAloud = () => {
  const aui = useAui();
  const { isAvailable, isSpeaking, toggle } = useReadAloud();
  if (!isAvailable) return null;
  const readMessage = () =>
    toggle(
      aui.message
        .getState()
        .content.flatMap((part) => (part.type === "text" ? [toSpeechText(part.text)] : []))
        .join("\n\n"),
    );
  return (
    <ChatIconButton
      label={isSpeaking ? "Stop reading" : "Read aloud"}
      aria-pressed={isSpeaking}
      onClick={readMessage}
    >
      {isSpeaking ? <StopIcon /> : <SpeakerHighIcon />}
    </ChatIconButton>
  );
};

const MessageRegenerate = () => (
  <ActionBarPrimitive.Reload asChild>
    <ChatIconButton label="Regenerate">
      <ArrowClockwiseIcon />
    </ChatIconButton>
  </ActionBarPrimitive.Reload>
);

const MessageEdit = () => (
  <ActionBarPrimitive.Edit asChild>
    <ChatIconButton label="Edit">
      <PencilSimpleIcon />
    </ChatIconButton>
  </ActionBarPrimitive.Edit>
);

const MessageFeedback = () => (
  <>
    <ActionBarPrimitive.FeedbackPositive asChild>
      <ChatIconButton label="Good response">
        <AuiIf condition={(s) => s.message.metadata.submittedFeedback?.type === "positive"}>
          <ThumbsUpIcon weight="fill" />
        </AuiIf>
        <AuiIf condition={(s) => s.message.metadata.submittedFeedback?.type !== "positive"}>
          <ThumbsUpIcon />
        </AuiIf>
      </ChatIconButton>
    </ActionBarPrimitive.FeedbackPositive>
    <ActionBarPrimitive.FeedbackNegative asChild>
      <ChatIconButton label="Bad response">
        <AuiIf condition={(s) => s.message.metadata.submittedFeedback?.type === "negative"}>
          <ThumbsDownIcon weight="fill" />
        </AuiIf>
        <AuiIf condition={(s) => s.message.metadata.submittedFeedback?.type !== "negative"}>
          <ThumbsDownIcon />
        </AuiIf>
      </ChatIconButton>
    </ActionBarPrimitive.FeedbackNegative>
  </>
);

const MessageBranches = () => (
  <BranchPickerPrimitive.Root
    hideWhenSingleBranch
    className="mr-1 inline-flex items-center text-xs text-muted-foreground"
  >
    <BranchPickerPrimitive.Previous asChild>
      <ChatIconButton label="Previous">
        <CaretLeftIcon />
      </ChatIconButton>
    </BranchPickerPrimitive.Previous>
    <span className="font-medium">
      <BranchPickerPrimitive.Number /> / <BranchPickerPrimitive.Count />
    </span>
    <BranchPickerPrimitive.Next asChild>
      <ChatIconButton label="Next">
        <CaretRightIcon />
      </ChatIconButton>
    </BranchPickerPrimitive.Next>
  </BranchPickerPrimitive.Root>
);

const MessageError = ({ canRetry }: { canRetry: boolean }) => (
  <MessagePrimitive.Error>
    <ErrorPrimitive.Root
      role="alert"
      className="mt-3 flex items-start gap-2.5 rounded-xl border border-bad/25 bg-bad/5 px-4 py-3 text-sm leading-6 text-bad"
    >
      <WarningCircleIcon weight="bold" className="mt-1 size-4 shrink-0" />
      <ErrorPrimitive.Message className="line-clamp-4 flex-1" />
      {canRetry && (
        <ActionBarPrimitive.Reload asChild>
          <Button variant="outline" size="sm" className="-my-0.5 shrink-0">
            <ArrowClockwiseIcon className="size-4" />
            Try again
          </Button>
        </ActionBarPrimitive.Reload>
      )}
    </ErrorPrimitive.Root>
  </MessagePrimitive.Error>
);

const useMessageSources = () =>
  useAuiState(
    (s) =>
      (
        s.message.content.find((part) => part.type === "data" && part.name === "sources") as
          { data: ChatSource[] } | undefined
      )?.data,
  );

const AssistantText = ({ text }: { text: string }) => {
  const files = useContext(ChatFileContext);
  const isRunning = useAuiState((s) => s.message.status?.type === "running");
  const sources = useMessageSources();
  const file = files ? findChatFile(text) : null;
  const withCitations = (value: string) => (sources ? linkCitations(value, sources) : value);
  if (!files || !file) return text.trim() ? <ChatMarkdown preprocess={withCitations} /> : null;

  const state = file.isComplete ? files.resolveFile(file) : "saving";
  // A file that never got stored, or was cut off by Stop, shows as code, so nothing is lost.
  if ((state === null || !file.isComplete) && !isRunning)
    return <ChatMarkdown preprocess={withCitations} />;

  const card =
    state && state !== "saving" ? (
      <ChatFileCard
        name={file.name}
        contentType={file.contentType}
        sizeBytes={state.sizeBytes ?? chatFileSize(file.body)}
        onOpen={() => files.onOpenFile(state.id)}
      />
    ) : (
      <ChatFileCard
        name={file.name}
        contentType={file.contentType}
        progress={file.isComplete ? "Saving…" : "Writing…"}
      />
    );
  return (
    <>
      {textBeforeChatFile(text) && (
        <ChatMarkdown preprocess={(value) => withCitations(textBeforeChatFile(value))} />
      )}
      {card}
      {textAfterChatFile(text) && (
        <ChatMarkdown preprocess={(value) => withCitations(textAfterChatFile(value))} />
      )}
    </>
  );
};

const AssistantThinking = () => {
  const startedAt = useAuiState((s) => s.message.createdAt);
  return <ThinkingIndicator startedAt={startedAt} className="py-1" />;
};

// IMPORTANT NOTE: groupConversationMessages dates a row without createdOn near the epoch; those times are hidden.
const EARLIEST_SHOWN_TIME = Date.UTC(2000, 0);

const MessageTime = () => {
  const createdAt = useAuiState((s) => s.message.createdAt);
  if (createdAt.getTime() < EARLIEST_SHOWN_TIME) return null;
  return (
    <time
      dateTime={createdAt.toISOString()}
      title={createdAt.toLocaleString()}
      className="self-center px-1.5 text-xs text-muted-foreground opacity-0 transition-opacity group-focus-within/message:opacity-100 group-hover/message:opacity-100"
    >
      {formatMessageTime(createdAt)}
    </time>
  );
};

const UserMessage = ({ readOnly }: { readOnly?: boolean }) => {
  const hasText = useHasText();
  const fullText = useAuiState((s) =>
    s.message.content
      .map((part) => (part.type === "text" ? part.text : ""))
      .filter(Boolean)
      .join("\n"),
  );
  const { skills, rest } = splitInlineSkillTokens(fullText);
  return (
    <MessagePrimitive.Root
      data-role="user"
      className={cn(
        "group/message mx-auto flex w-full max-w-[var(--chat-column)] flex-col items-end gap-1 pb-2 pt-6",
        useMessageEntranceClass(),
      )}
    >
      <div className="flex max-w-[85%] flex-wrap justify-end gap-2 pb-1 empty:hidden">
        <MessagePrimitive.Attachments>
          {() => <ChatAttachment readOnly={readOnly} />}
        </MessagePrimitive.Attachments>
      </div>
      {hasText && (
        <>
          <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-xl bg-sunken px-4 py-2.5 text-[14.5px] leading-7 text-ink dark:bg-fill">
            {skills.length > 0 && (
              <span className="mb-1 flex flex-wrap gap-1">
                {skills.map((name) => (
                  <ChatSkillToken key={name} name={name} />
                ))}
              </span>
            )}
            {rest ? <span>{rest}</span> : null}
          </div>
          {!readOnly && (
            <ActionBarPrimitive.Root
              data-chat-print-hide
              hideWhenRunning
              className="flex opacity-0 transition-opacity focus-within:opacity-100 group-hover/message:opacity-100"
            >
              <MessageTime />
              <MessageEdit />
              <MessageCopy />
              <MessageBranches />
            </ActionBarPrimitive.Root>
          )}
        </>
      )}
    </MessagePrimitive.Root>
  );
};

const EditComposer = () => (
  <MessagePrimitive.Root className="mx-auto flex w-full max-w-[var(--chat-column)] flex-col items-end pb-2 pt-6">
    <ComposerPrimitive.Root className="flex w-full max-w-[85%] flex-col rounded-xl border border-line bg-surface focus-within:border-line-strong">
      <ComposerPrimitive.Input
        autoFocus
        aria-label="Edit message"
        className="max-h-[min(40vh,18rem)] min-h-[3.25rem] w-full resize-none bg-transparent px-4 pb-1 pt-3 text-[14.5px] leading-7 text-ink outline-none"
      />
      <div className="flex justify-end gap-2 px-3 pb-3">
        <ComposerPrimitive.Cancel asChild>
          <Button variant="ghost">Cancel</Button>
        </ComposerPrimitive.Cancel>
        <ComposerPrimitive.Send asChild>
          <Button>Send</Button>
        </ComposerPrimitive.Send>
      </div>
    </ComposerPrimitive.Root>
  </MessagePrimitive.Root>
);

const AssistantMessage = ({ readOnly }: { readOnly?: boolean }) => {
  const isLast = useAuiState((s) => s.message.isLast);
  const BuildResult = useContext(ChatBuildContext)?.Result;
  const hasBuildResult = useAuiState((s) =>
    s.message.content.some((part) => !!buildResultOf(part as PartState)),
  );
  const hasText = useHasText();
  const hasAgentPart = useAuiState((s) =>
    s.message.content.some((part) => part.type === "data" && part.name === "agent"),
  );
  const fallbackAgent = useAuiState(
    (s) => (s.message.metadata as { custom?: { agent?: unknown } }).custom?.agent ?? undefined,
  );
  return (
    <MessagePrimitive.Root
      data-role="assistant"
      className={cn(
        "group/message mx-auto w-full max-w-[var(--chat-column)] py-2",
        useMessageEntranceClass(),
      )}
    >
      <div className="text-[14.5px] leading-7 text-ink">
        {!hasAgentPart && fallbackAgent ? <ChatAgentLabel agent={fallbackAgent} /> : null}
        <MessagePrimitive.GroupedParts groupBy={groupActivity} indicator="empty">
          {({ part, children }) => {
            switch (part.type) {
              case "group-activity":
                return <ChatActivity indices={part.indices}>{children}</ChatActivity>;
              case "text":
                return <AssistantText text={part.text} />;
              case "reasoning":
                return part.text.trim() ? <ChatReasoningStep text={part.text} /> : null;
              case "data":
                if (part.name === "skill") {
                  const skill = skillPart(part.data);
                  return <ChatSkillStep name={skill.name} source={skill.source} />;
                }
                if (part.name === "sources")
                  return <ChatSources sources={part.data as ChatSource[]} />;
                if (part.name === "agent") return <ChatAgentLabel agent={part.data} />;
                if (part.name === "handover")
                  return <ChatHandoverDivider handover={part.data as ChatHandoverData} />;
                return null;
              case "tool-call":
                if (part.toolName === NAVIGATE_TOOL_NAME)
                  return <ChatDestination args={part.args} />;
                if (BuildResult && buildResultOf(part))
                  return <BuildResult result={buildResultOf(part)!} />;
                if (reconnectOf(part)) {
                  const reconnect = reconnectOf(part)!;
                  return (
                    <ChatReconnect
                      credentialId={reconnect.credentialId}
                      canReconnect={reconnect.canReconnect}
                    />
                  );
                }
                return part.approval ? <ChatApproval {...part} /> : <ChatToolStep {...part} />;
              case "indicator":
                return <AssistantThinking />;
              default:
                return null;
            }
          }}
        </MessagePrimitive.GroupedParts>
        <ChatSandboxFiles />
        <ChatApprovalBulkBar />
      </div>
      <MessageError canRetry={!readOnly && isLast} />
      {!readOnly && (hasText || isLast) && (
        <ActionBarPrimitive.Root
          data-chat-print-hide
          hideWhenRunning
          className={cn(
            "-ml-2 mt-1 flex transition-opacity focus-within:opacity-100 group-hover/message:opacity-100",
            !isLast && "opacity-0",
          )}
        >
          {hasText && <MessageBranches />}
          {hasText && <MessageCopy />}
          {hasText && <MessageReadAloud />}
          {hasText && <MessageFeedback />}
          {isLast && !hasBuildResult && <MessageRegenerate />}
          {hasText && <MessageTime />}
        </ActionBarPrimitive.Root>
      )}
    </MessagePrimitive.Root>
  );
};

/** Renders the current thread message by role. */
export const ChatMessage = ({ readOnly }: { readOnly?: boolean }) => {
  const role = useAuiState((s) => s.message.role);
  const isEditing = useAuiState((s) => s.message.composer.isEditing);
  if (isEditing) return readOnly ? null : <EditComposer />;
  return role === "user" ? (
    <UserMessage readOnly={readOnly} />
  ) : (
    <AssistantMessage readOnly={readOnly} />
  );
};
