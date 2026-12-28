import { ScrollArea } from "@avplatform/ui/scroll";
import { type ReactNode, type RefObject, useMemo } from "react";

import { useVoiceHistorySelection } from "../use-voice-history-selection.hook";
import type {
  VoiceHistoryEvent,
  VoiceHistorySession,
  VoiceHistoryToolSummary,
  VoiceHistoryViewModel,
} from "../voice-history.type";
import { VoiceHistorySidebar } from "./VoiceHistorySidebar";
import { VoiceHistoryTranscript } from "./VoiceHistoryTranscript";

type VoiceCallDetailProps = {
  conversationId: string;
  view: VoiceHistoryViewModel;
  session: VoiceHistorySession | null;
  callRows?: { label: string; value: string }[];
  /** The recording player, shown above the transcript. */
  recording: ReactNode;
  audioRef: RefObject<HTMLAudioElement>;
  recordingStartedAt?: string | null;
  audioSeconds?: number;
};

const toOffsetSeconds = (
  createdAt: string,
  startedAt: string | null | undefined,
): number | null => {
  if (!startedAt) return null;
  const offset = (new Date(createdAt).getTime() - new Date(startedAt).getTime()) / 1000;
  return Number.isFinite(offset) ? offset : null;
};

/** One voice call: its details beside the recording and transcript, stacked on narrow screens. */
export const VoiceCallDetail = ({
  conversationId,
  view,
  session,
  callRows,
  recording,
  audioRef,
  recordingStartedAt,
  audioSeconds = 0,
}: VoiceCallDetailProps) => {
  const selection = useVoiceHistorySelection(view, conversationId);

  const activeId = useMemo(() => {
    if (audioSeconds <= 0) return undefined;
    const heard = view.items.filter((item) => {
      const offset = toOffsetSeconds(item.createdAt, recordingStartedAt);
      return offset !== null && offset >= 0 && offset <= audioSeconds;
    });
    return heard.at(-1)?.id;
  }, [view, recordingStartedAt, audioSeconds]);

  const seekTo = (createdAt: string) => {
    const offset = toOffsetSeconds(createdAt, recordingStartedAt);
    if (audioRef.current && offset !== null) audioRef.current.currentTime = Math.max(0, offset);
  };

  const handleSelectEvent = (event: VoiceHistoryEvent) => {
    selection.handleSelectEvent(event);
    seekTo(event.createdAt);
  };

  const handleSelectTool = (tool: VoiceHistoryToolSummary) => {
    const item = view.items.find(({ id }) => id === tool.firstItemId);
    if (!item) return;
    selection.handleSelectItem(item);
    seekTo(item.createdAt);
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto xl:flex-row xl:overflow-hidden">
      <aside
        className="flex h-96 shrink-0 flex-col overflow-hidden border-b border-line xl:h-auto xl:w-[45%] xl:max-w-[44rem] xl:border-b-0 xl:border-r"
        aria-label="Call details"
      >
        <VoiceHistorySidebar
          overview={view.overview}
          callRows={callRows}
          events={view.events}
          session={session}
          selectedEventId={selection.selectedEventId}
          selectedEvent={selection.selectedEvent}
          selectedItem={selection.selectedItem}
          onSelectEvent={handleSelectEvent}
          onSelectTool={handleSelectTool}
          onCloseInspect={selection.clearSelection}
        />
      </aside>
      <section
        className="flex h-[36rem] min-w-0 shrink-0 flex-col xl:h-auto xl:flex-1 xl:shrink"
        aria-label="Transcript"
      >
        {recording}
        <ScrollArea className="min-h-0 flex-1">
          <div className="px-6 py-4">
            {view.isReconstructed || session?.recorded === false ? (
              <p className="mx-auto mb-3 w-full max-w-[60rem] rounded bg-warn/10 px-3 py-2 text-2xs text-warn">
                Reconstructed from stored messages
                {session?.recorded === false
                  ? " · Configuration was not recorded for this conversation"
                  : ""}
              </p>
            ) : null}
            <VoiceHistoryTranscript
              items={view.items}
              selectedId={selection.selectedItemId}
              activeId={activeId}
              onSelect={selection.handleSelectItem}
            />
          </div>
        </ScrollArea>
      </section>
    </div>
  );
};
