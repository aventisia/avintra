import { cn } from "@avplatform/ui/lib";
import { CheckIcon, CopyIcon, XIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";

import {
  formatVoiceHistoryDateTime,
  formatVoiceHistoryElapsed,
} from "../voice-history-adapter.util";
import { formatVoiceHistoryConfig } from "../voice-history-config.util";
import type {
  VoiceHistoryEvent,
  VoiceHistoryItem,
  VoiceHistorySession,
} from "../voice-history.type";

type Props = {
  events: VoiceHistoryEvent[];
  session: VoiceHistorySession | null;
  selectedEventId?: string | null;
  selectedEvent?: VoiceHistoryEvent | null;
  selectedItem?: VoiceHistoryItem | null;
  onSelectEvent?: (event: VoiceHistoryEvent) => void;
  onCloseInspect?: () => void;
};

export const VoiceHistorySidebar = ({
  events,
  session,
  selectedEventId,
  selectedEvent,
  selectedItem,
  onSelectEvent,
  onCloseInspect,
}: Props) => {
  const [tab, setTab] = useState<"events" | "config">("events");
  const [copied, setCopied] = useState(false);
  const copyTimer = useRef<number | undefined>(undefined);
  const inspecting = selectedItem != null || selectedEvent != null;

  useEffect(
    () => () => {
      window.clearTimeout(copyTimer.current);
    },
    [],
  );

  const openInspect = (event: VoiceHistoryEvent) => {
    setCopied(false);
    onSelectEvent?.(event);
  };

  const closeInspect = () => {
    setCopied(false);
    onCloseInspect?.();
  };

  if (inspecting) {
    const payload = selectedItem ?? selectedEvent;
    const payloadText = JSON.stringify(payload, null, 2);
    const copyPayload = async () => {
      try {
        await navigator.clipboard.writeText(payloadText);
        setCopied(true);
        window.clearTimeout(copyTimer.current);
        copyTimer.current = window.setTimeout(() => setCopied(false), 1500);
      } catch {
        setCopied(false);
      }
    };
    return (
      <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-line px-4 py-2">
          <span className="text-label font-medium uppercase text-muted-foreground">Inspect</span>
          <span className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void copyPayload()}
              aria-label="Copy JSON"
              title="Copy JSON"
              className="rounded p-1 text-muted-foreground hover:bg-hover hover:text-ink"
            >
              {copied ? (
                <CheckIcon className="size-4 text-ok" aria-hidden="true" />
              ) : (
                <CopyIcon className="size-4" aria-hidden="true" />
              )}
            </button>
            <button
              type="button"
              onClick={closeInspect}
              aria-label="Close inspect"
              className="rounded p-1 text-muted-foreground hover:bg-hover hover:text-ink"
            >
              <XIcon className="size-4" aria-hidden="true" />
            </button>
          </span>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          <pre className="max-h-full overflow-auto whitespace-pre-wrap break-words rounded-xl border border-line bg-sunken px-3 py-2 font-mono text-xs leading-5 text-ink-2">
            {payloadText}
          </pre>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
      <div
        className="flex shrink-0 gap-1 border-b border-line p-2"
        role="tablist"
        aria-label="History panels"
      >
        {(["events", "config"] as const).map((value) => (
          <button
            key={value}
            role="tab"
            aria-selected={tab === value}
            type="button"
            onClick={() => setTab(value)}
            className={cn(
              "rounded-md px-3 py-1 text-body-sm",
              tab === value ? "bg-sunken text-ink" : "text-muted-foreground hover:text-ink",
            )}
          >
            {value === "events" ? "Events" : "Config"}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {tab === "events" ? (
          <ol className="flex min-h-0 flex-col gap-px">
            {session === null ? (
              <li className="rounded-md bg-warn/10 px-3 py-2 text-2xs text-warn">
                Reconstructed from stored messages
              </li>
            ) : null}
            {events.map((event) => (
              <li key={event.id}>
                <button
                  type="button"
                  onClick={() => openInspect(event)}
                  title={formatVoiceHistoryDateTime(event.createdAt)}
                  className={cn(
                    "flex w-full flex-col gap-0.5 rounded-sm px-2 py-1.5 text-left hover:bg-hover",
                    event.id === selectedEventId ? "bg-sunken" : undefined,
                  )}
                >
                  <span className="flex items-center gap-2">
                    <span className="shrink-0 tabular-nums text-xs text-muted-foreground">
                      {formatVoiceHistoryElapsed(event.elapsedMs)}
                    </span>
                    <span className="min-w-0 truncate text-body-sm font-medium text-ink">
                      {event.title}
                    </span>
                  </span>
                  <span className="truncate pl-px text-xs text-muted-foreground">
                    {event.description}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        ) : (
          <div className="flex flex-col gap-4 p-2">
            {session === null ? (
              <p className="text-body-sm text-muted-foreground">
                Configuration was not recorded for this conversation
              </p>
            ) : (
              <>
                <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                  Mode: {session.mode === "not_recorded" ? "Mode not recorded" : session.mode}
                </p>
                {formatVoiceHistoryConfig(session.config as Record<string, unknown> | null).map(
                  (section) => (
                    <section key={section.title} className="flex flex-col gap-1">
                      <h4 className="text-label font-medium uppercase text-muted-foreground">
                        {section.title}
                      </h4>
                      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                        {section.rows.map((row) => (
                          <div key={row.label} className="contents">
                            <dt className="text-2xs text-muted-foreground">{row.label}</dt>
                            <dd className="break-words text-2xs text-ink">{row.value}</dd>
                          </div>
                        ))}
                      </dl>
                    </section>
                  ),
                )}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
