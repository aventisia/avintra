import { ChatSession, toThreadMessages } from "@avplatform/chat";
import { EmptyState } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { ScrollArea } from "@avplatform/ui/scroll";
import { ChatsCircleIcon, WarningIcon } from "@phosphor-icons/react";
import { useMemo, useState } from "react";

import {
  DayTimeline,
  DayTimelineCount,
  DayTimelineEntry,
  DayTimelineItem,
  DayTimelineSection,
  DayTimelineSkeleton,
} from "@/components/day-timeline";
import { DetailPaneHeader } from "@/components/panel/components/DetailPaneHeader";
import {
  LEFT_DOCK_PANEL_WIDTH,
  LEFT_DOCK_TITLE_CLASS,
} from "@/components/panel/left-dock-panel.constant";
import { studioChatSessionHost } from "@/features/react-flow/utils/studio-chat-session-host.util";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import {
  useChatConversationMessages,
  useChatConversations,
} from "../hooks/useChatConversations.hook";
import type { ChatConversationDay, ChatConversationSummary } from "../utils/chat-conversation.util";
import { groupChatConversationsByDay } from "../utils/chat-conversation.util";

const formatTime = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? "-"
    : date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
};

const formatStartedAt = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? "-"
    : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
};

const ChatLog = ({
  days,
  selectedId,
  onSelect,
}: {
  days: ChatConversationDay[];
  selectedId?: string;
  onSelect: (id: string) => void;
}) => (
  <DayTimeline days={days} selectedId={selectedId}>
    {days.map((day, index) => (
      <DayTimelineSection
        key={day.date}
        day={day.date}
        startedAt={day.startedAt}
        isFirst={index === 0}
        isLast={index === days.length - 1}
        meta={<DayTimelineCount count={day.entries.length} noun="conversation" />}
      >
        {day.entries.map((conversation) => (
          <DayTimelineItem key={conversation.id}>
            <DayTimelineEntry
              isSelected={conversation.id === selectedId}
              onSelect={() => onSelect(conversation.id)}
              markerClassName={cn(
                "rounded-full",
                conversation.id === selectedId ? "bg-ink" : "bg-line-strong",
              )}
              title={formatTime(conversation.startedAt)}
              aside={formatStartedAt(conversation.startedAt).split(", ").slice(0, 2).join(", ")}
              subtitle={
                <span className="truncate text-muted-foreground" title={conversation.title}>
                  {conversation.title}
                </span>
              }
            />
          </DayTimelineItem>
        ))}
      </DayTimelineSection>
    ))}
  </DayTimeline>
);

const ConversationDetail = ({
  conversation,
  messages,
  isLoadingMessages,
  isMessagesError,
}: {
  conversation: ChatConversationSummary;
  messages: Parameters<typeof toThreadMessages>[0];
  isLoadingMessages: boolean;
  isMessagesError: boolean;
}) => {
  const threadMessages = useMemo(() => toThreadMessages(messages), [messages]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <DetailPaneHeader
        Icon={ChatsCircleIcon}
        eyebrow={formatStartedAt(conversation.startedAt)}
        title={conversation.title}
      />
      <div className="min-h-0 flex-1">
        {isLoadingMessages ? (
          <p className="px-6 py-5 text-body-sm text-muted-foreground">Loading transcript…</p>
        ) : isMessagesError ? (
          <p className="px-6 py-5 text-body-sm text-bad">The transcript could not be loaded.</p>
        ) : messages.length ? (
          <ChatSession
            key={conversation.id}
            host={studioChatSessionHost}
            initialMessages={threadMessages}
            thread={{ readOnly: true }}
          />
        ) : (
          <p className="px-6 py-5 text-body-sm text-muted-foreground">
            No messages were recorded for this conversation.
          </p>
        )}
      </div>
    </div>
  );
};

/** Chat agent conversations: saved conversations on the left, the selected read-only transcript on the right. */
export const ChatConversations = () => {
  const flowVersionId = useCurrentFlowStore((state) => state.currentFlow.versionId);
  const {
    data: conversations = [],
    isLoading,
    isError,
    refetch,
  } = useChatConversations(flowVersionId);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const days = useMemo(() => groupChatConversationsByDay(conversations), [conversations]);

  const selected =
    conversations.find((conversation) => conversation.id === selectedId) ?? days[0]?.entries[0];
  const {
    data: messages = [],
    isLoading: isLoadingMessages,
    isError: isMessagesError,
  } = useChatConversationMessages(selected?.id);

  return (
    <div className="flex h-full bg-surface">
      <aside
        aria-label="Conversations"
        className={cn("flex shrink-0 flex-col border-r border-line", LEFT_DOCK_PANEL_WIDTH)}
      >
        <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-line pl-4 pr-2">
          <h1 className={cn("text-ink", LEFT_DOCK_TITLE_CLASS)}>Conversations</h1>
          {conversations.length > 0 && (
            <DayTimelineCount count={conversations.length} noun="conversation" />
          )}
        </div>
        <ScrollArea className="min-h-0 flex-1">
          {isLoading ? (
            <DayTimelineSkeleton label="Loading conversations" />
          ) : isError ? (
            <EmptyState
              Icon={WarningIcon}
              primaryMessage="Could not load conversations"
              secondaryMessage="Something went wrong while fetching this version's conversations."
              action={
                <Button size="sm" variant="outline" onClick={() => refetch()}>
                  Retry
                </Button>
              }
            />
          ) : conversations.length ? (
            <div className="pb-2">
              <ChatLog days={days} selectedId={selected?.id} onSelect={setSelectedId} />
            </div>
          ) : (
            <EmptyState
              Icon={ChatsCircleIcon}
              primaryMessage="No conversations for this version"
              secondaryMessage="Chat with this agent to see conversations here. Test chats are not saved."
            />
          )}
        </ScrollArea>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        {selected ? (
          <ConversationDetail
            conversation={selected}
            messages={messages}
            isLoadingMessages={isLoadingMessages}
            isMessagesError={isMessagesError}
          />
        ) : (
          <EmptyState
            Icon={ChatsCircleIcon}
            primaryMessage="Select a conversation"
            secondaryMessage="Its read-only transcript appears here."
          />
        )}
      </main>
    </div>
  );
};
