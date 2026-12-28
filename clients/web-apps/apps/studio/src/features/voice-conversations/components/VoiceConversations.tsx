import { VoiceCallDetail, formatVoiceHistoryDuration } from "@avplatform/assistant-chat";
import { EmptyState } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { ScrollArea } from "@avplatform/ui/scroll";
import { PhoneCallIcon, WarningIcon } from "@phosphor-icons/react";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  DayTimeline,
  DayTimelineCount,
  DayTimelineEntry,
  DayTimelineItem,
  DayTimelineSection,
  DayTimelineSkeleton,
} from "@/components/day-timeline";
import { DetailPaneHeader } from "@/components/panel/components/DetailPaneHeader";
import { LEFT_DOCK_TITLE_CLASS } from "@/components/panel/left-dock-panel.constant";
import { useFetchFlowToLoad } from "@/features/react-flow/hooks/useFetchFlowToLoad";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { useVoiceConversationRecording } from "../hooks/useVoiceConversationRecording.hook";
import {
  useVoiceConversationHistory,
  useVoiceConversations,
} from "../hooks/useVoiceConversations.hook";
import type {
  VoiceConversationDay,
  VoiceConversationOutcome,
  VoiceConversationSummary,
} from "../types/voice-conversation.type";
import { groupConversationsByDay } from "../utils/voice-conversation.util";
import { VoiceConversationRecording } from "./VoiceConversationRecording";

const OUTCOMES: Record<
  VoiceConversationOutcome,
  { label: string; variant: "completed" | "running" | "failed"; text: string; marker: string }
> = {
  completed: {
    label: "Completed",
    variant: "completed",
    text: "text-ok",
    marker: "rounded-full bg-current",
  },
  active: {
    label: "In progress",
    variant: "running",
    text: "text-live",
    marker: "size-2 rounded-full border-[1.5px] border-current",
  },
  error: {
    label: "Error",
    variant: "failed",
    text: "text-bad",
    marker: "rounded-[1px] bg-current",
  },
};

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

const CallLog = ({
  days,
  selectedId,
  onSelect,
}: {
  days: VoiceConversationDay[];
  selectedId?: string;
  onSelect: (id: string) => void;
}) => {
  return (
    <DayTimeline days={days} selectedId={selectedId}>
      {days.map((day, index) => {
        const errorCount = day.entries.filter((entry) => entry.outcome === "error").length;
        return (
          <DayTimelineSection
            key={day.date}
            day={day.date}
            startedAt={day.startedAt}
            isFirst={index === 0}
            isLast={index === days.length - 1}
            meta={
              <>
                {errorCount > 0 ? (
                  <span className="rounded-full bg-bad/10 px-1.5 py-px text-2xs font-medium tabular-nums text-bad">
                    {errorCount} {errorCount === 1 ? "error" : "errors"}
                  </span>
                ) : null}
                <DayTimelineCount count={day.entries.length} noun="call" />
              </>
            }
          >
            {day.entries.map((conversation) => {
              const outcome = OUTCOMES[conversation.outcome];
              return (
                <DayTimelineItem key={conversation.id}>
                  <DayTimelineEntry
                    isSelected={conversation.id === selectedId}
                    onSelect={() => onSelect(conversation.id)}
                    markerClassName={cn(outcome.marker, outcome.text)}
                    title={formatTime(conversation.startedAt)}
                    aside={formatVoiceHistoryDuration(conversation.durationMs)}
                    subtitle={
                      <>
                        <span className={cn("shrink-0 font-medium", outcome.text)}>
                          {outcome.label}
                        </span>
                        <span aria-hidden="true" className="text-line-strong">
                          ·
                        </span>
                        <span className="truncate text-muted-foreground" title={conversation.title}>
                          {conversation.title}
                        </span>
                      </>
                    }
                  />
                </DayTimelineItem>
              );
            })}
          </DayTimelineSection>
        );
      })}
    </DayTimeline>
  );
};

const ConversationDetail = ({ conversation }: { conversation: VoiceConversationSummary }) => {
  const outcome = OUTCOMES[conversation.outcome];
  const { data: history, isLoading: isLoadingHistory } = useVoiceConversationHistory(
    conversation.id,
  );
  const recording = useVoiceConversationRecording(
    conversation.id,
    history && !history.view.overview.isInProgress
      ? history.conversation.lastModifiedOn
      : undefined,
  );
  const [audioSeconds, setAudioSeconds] = useState(0);
  const audioRef = useRef<HTMLAudioElement>(null);
  const flow = useCurrentFlowStore((state) => state.currentFlow);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <DetailPaneHeader
        Icon={PhoneCallIcon}
        eyebrow={formatStartedAt(conversation.startedAt)}
        title={conversation.title}
        aside={<Badge variant={outcome.variant}>{outcome.label}</Badge>}
      />

      {isLoadingHistory ? (
        <p className="px-6 py-5 text-body-sm text-muted-foreground">Loading transcript…</p>
      ) : !history ? (
        <p className="px-6 py-5 text-body-sm text-bad">The transcript could not be loaded.</p>
      ) : (
        <VoiceCallDetail
          conversationId={conversation.id}
          view={history.view}
          session={history.session}
          callRows={[
            { label: "Agent", value: flow.name },
            { label: "Version", value: String(flow.versionNumber) },
          ]}
          audioRef={audioRef}
          audioSeconds={audioSeconds}
          recordingStartedAt={
            recording.data?.kind === "playable" ? recording.data.startedAt : undefined
          }
          recording={
            <VoiceConversationRecording
              audioRef={audioRef}
              recording={recording.data}
              isLoading={recording.isLoading}
              isError={recording.isError}
              isFetching={recording.isFetching}
              onReload={() => recording.refetch()}
              onTimeUpdate={setAudioSeconds}
            />
          }
        />
      )}
    </div>
  );
};

/** Voice agent call log: calls grouped by day on the left, then the selected call's details and transcript. */
export const VoiceConversations = () => {
  useFetchFlowToLoad();
  const flowVersionId = useCurrentFlowStore((state) => state.currentFlow.versionId);
  const {
    data: conversations = [],
    isLoading,
    isError,
    refetch,
  } = useVoiceConversations(flowVersionId, true);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const days = useMemo(() => groupConversationsByDay(conversations), [conversations]);

  const selected =
    conversations.find((conversation) => conversation.id === selectedId) ?? days[0]?.entries[0];
  const shownId = selected?.id;

  useEffect(() => {
    if (shownId) setSelectedId(shownId);
  }, [shownId]);

  return (
    <div className="flex h-full flex-col bg-surface md:flex-row">
      <aside
        aria-label="Call log"
        className="flex h-52 shrink-0 flex-col border-b border-line md:h-auto md:w-[21rem] md:border-b-0 md:border-r"
      >
        <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-line pl-4 pr-2">
          <h1 className={cn("text-ink", LEFT_DOCK_TITLE_CLASS)}>Call log</h1>
          {conversations.length > 0 && (
            <DayTimelineCount count={conversations.length} noun="call" />
          )}
        </div>
        <ScrollArea className="min-h-0 flex-1">
          {isLoading ? (
            <DayTimelineSkeleton label="Loading calls" />
          ) : isError && !conversations.length ? (
            <EmptyState
              Icon={WarningIcon}
              primaryMessage="Could not load calls"
              secondaryMessage="Something went wrong while fetching this version's calls."
              action={
                <Button size="sm" variant="outline" onClick={() => refetch()}>
                  Retry
                </Button>
              }
            />
          ) : conversations.length ? (
            <div className="pb-2">
              <CallLog days={days} selectedId={selected?.id} onSelect={setSelectedId} />
            </div>
          ) : (
            <EmptyState
              Icon={PhoneCallIcon}
              primaryMessage="No calls for this version"
              secondaryMessage="Start a test call to record the first one."
            />
          )}
        </ScrollArea>
      </aside>

      <main className="flex min-h-0 min-w-0 flex-1 flex-col">
        {selected ? (
          <ConversationDetail key={selected.id} conversation={selected} />
        ) : (
          <EmptyState
            Icon={PhoneCallIcon}
            primaryMessage="Select a call"
            secondaryMessage="Its transcript, timing and tool calls appear here."
          />
        )}
      </main>
    </div>
  );
};
