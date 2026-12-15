import { useEffect, useMemo, useState } from "react";

import type {
  VoiceHistoryEvent,
  VoiceHistoryItem,
  VoiceHistoryViewModel,
} from "./voice-history.type";

export const useVoiceHistorySelection = (
  view: VoiceHistoryViewModel | undefined,
  resetKey?: string,
) => {
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);

  useEffect(() => {
    setSelectedItemId(null);
    setSelectedEventId(null);
  }, [resetKey]);

  const selectedItem = useMemo(
    () => view?.items.find((item) => item.id === selectedItemId) ?? null,
    [view, selectedItemId],
  );
  const selectedEvent = useMemo(
    () => view?.events.find((event) => event.id === selectedEventId) ?? null,
    [view, selectedEventId],
  );

  const handleSelectItem = (item: VoiceHistoryItem) => {
    setSelectedItemId(item.id);
    setSelectedEventId(`event-${item.id}`);
  };

  const handleSelectEvent = (event: VoiceHistoryEvent) => {
    setSelectedEventId(event.id);
    const direct = view?.items.find((item) => item.id === event.correlationId) ?? null;
    const stripped =
      view?.items.find(
        (item) =>
          item.id === event.correlationId.replace(/^tool-call:/, "").replace(/^tool-result:/, ""),
      ) ?? null;
    setSelectedItemId(direct?.id ?? stripped?.id ?? null);
  };

  const clearSelection = () => {
    setSelectedItemId(null);
    setSelectedEventId(null);
  };

  return {
    selectedItemId,
    selectedEventId,
    selectedItem,
    selectedEvent,
    handleSelectItem,
    handleSelectEvent,
    clearSelection,
  };
};
