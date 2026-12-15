import {
  VoiceHistorySidebar,
  VoiceHistoryTranscript,
  normalizeVoiceHistory,
  toVoiceHistoryInput,
  useVoiceHistorySelection,
} from "@avplatform/assistant-chat";
import { useMemo } from "react";

import type { AdminConversationDto } from "../../dtos/conversations-table-dto";

export default function VoiceHistoryDetail({ data }: { data: AdminConversationDto }) {
  const input = useMemo(
    () =>
      toVoiceHistoryInput(
        {
          id: data.id,
          flowVersionId: data.flowVersionId,
          channel: data.channel,
          status: String(data.status),
          createdOn: new Date(data.timestamp).toISOString(),
          lastModifiedOn: new Date(data.timestamp).toISOString(),
        },
        data.voiceHistory ?? null,
        (data.messages ?? []).map((message) => ({
          id: message.id ?? `${data.id}-${String(message.createdOn)}`,
          content: message.content,
          role: String(message.role),
          metadata: (message.metadata ?? null) as Record<string, unknown> | null,
          createdOn:
            message.createdOn instanceof Date
              ? message.createdOn.toISOString()
              : String(message.createdOn),
        })),
      ),
    [data],
  );

  const view = useMemo(
    () => normalizeVoiceHistory(input.conversation, input.session, input.rows),
    [input],
  );

  const {
    selectedItemId,
    selectedEventId,
    selectedItem,
    selectedEvent,
    handleSelectItem,
    handleSelectEvent,
    clearSelection,
  } = useVoiceHistorySelection(view, data.id);

  return (
    <div className="flex h-full min-h-0">
      <div className="min-h-0 flex-1 overflow-auto px-4 py-4">
        {view.isEmpty ? (
          <p className="text-sm text-muted-foreground">No messages recorded</p>
        ) : (
          <>
            {view.isReconstructed || input.session?.recorded === false ? (
              <p className="mx-auto mb-3 w-full max-w-xl rounded bg-warn/10 px-3 py-2 text-xs text-warn">
                Reconstructed from stored messages
                {input.session?.mode === "not_recorded"
                  ? " · Configuration was not recorded for this conversation"
                  : ""}
              </p>
            ) : null}
            <VoiceHistoryTranscript
              items={view.items}
              selectedId={selectedItemId}
              onSelect={handleSelectItem}
            />
          </>
        )}
      </div>
      <aside
        className="hidden w-[21rem] min-h-0 shrink-0 flex-col overflow-hidden border-l border-line md:flex"
        aria-label="History details"
      >
        <VoiceHistorySidebar
          events={view.events}
          session={input.session}
          selectedEventId={selectedEventId}
          selectedEvent={selectedEvent}
          selectedItem={selectedItem}
          onSelectEvent={handleSelectEvent}
          onCloseInspect={clearSelection}
        />
      </aside>
    </div>
  );
}
