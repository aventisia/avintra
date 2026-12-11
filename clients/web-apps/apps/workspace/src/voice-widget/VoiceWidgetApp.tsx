import { useLiveVoiceCall } from "@avplatform/assistant-chat";
import { Button } from "@avplatform/ui/buttons";
import {
  MicrophoneIcon,
  MicrophoneSlashIcon,
  PhoneDisconnectIcon,
  PhoneIcon,
  SpeakerHighIcon,
  XIcon,
} from "@phosphor-icons/react";
import { useState } from "react";

import { type WidgetConfig, closeWidget, readWidgetBootstrap } from "./widget-config.util";
import { createWidgetVoiceSession } from "./widget-session.apis";

const STATE_LABELS = {
  idle: "Ready when you are",
  connecting: "Connecting…",
  listening: "Listening",
  thinking: "Thinking…",
  speaking: "Speaking",
  ended: "Call ended",
  error: "Could not connect",
} as const;

const formatCallTime = (ms: number) => {
  const totalSeconds = Math.floor(ms / 1000);
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, "0")}`;
};

const WidgetCall = ({ config }: { config: WidgetConfig }) => {
  const [isClosed, setIsClosed] = useState(false);
  const call = useLiveVoiceCall({
    flowVersionId: "widget",
    mode: "live",
    createSession: (_request, signal) => createWidgetVoiceSession(config, signal),
  });

  const lastTurn = [...call.turns].reverse().find((turn) => !turn.isInterim && turn.text);
  const statusLabel = call.isReconnecting
    ? "Reconnecting…"
    : call.isMuted && call.state === "listening"
      ? "Muted"
      : STATE_LABELS[call.state];

  const close = () => {
    if (call.isActive) call.end();
    setIsClosed(true);
    closeWidget(config.hostOrigin);
  };

  if (isClosed) return null;

  return (
    <div className="flex h-dvh flex-col bg-surface text-ink">
      <header className="flex items-center gap-2 border-b border-line px-4 py-3">
        <span className="grid size-8 shrink-0 place-items-center rounded-full bg-primary/10 text-primary-text">
          <MicrophoneIcon aria-hidden="true" className="size-4" />
        </span>
        <p className="min-w-0 flex-1 truncate text-body font-semibold">{config.title}</p>
        {call.callMs > 0 && (
          <span className="text-hint tabular-nums text-muted-foreground">
            {formatCallTime(call.callMs)}
          </span>
        )}
        <button
          type="button"
          aria-label="Close voice assistant"
          onClick={close}
          className="grid size-8 place-items-center rounded-md text-ink-2 hover:bg-hover focus-visible:shadow-focus focus-visible:outline-none"
        >
          <XIcon aria-hidden="true" className="size-4" />
        </button>
      </header>

      <main className="flex min-h-0 flex-1 flex-col items-center justify-center gap-4 px-5 py-6 text-center">
        <div
          aria-hidden="true"
          className={[
            "grid size-24 place-items-center rounded-full bg-primary/10 text-primary-text ring-8 ring-primary/5",
            call.state === "connecting" || call.state === "thinking" || call.state === "speaking"
              ? "motion-safe:animate-pulse"
              : "",
          ].join(" ")}
        >
          <MicrophoneIcon className="size-10" />
        </div>

        <div aria-live="polite" className="space-y-1">
          <p className="text-heading">{statusLabel}</p>
          {call.state === "idle" && (
            <p className="text-body-sm text-muted-foreground">
              Start the call and allow microphone access to talk with us.
            </p>
          )}
          {call.state === "ended" && (
            <p className="text-body-sm text-muted-foreground">Thanks for calling.</p>
          )}
        </div>

        {lastTurn && call.isActive && (
          <p className="line-clamp-3 max-w-full text-body-sm text-ink-2">
            <span className="font-semibold text-muted-foreground">
              {lastTurn.speaker === "agent" ? config.title : "You"}:
            </span>{" "}
            {lastTurn.text}
          </p>
        )}

        {call.error && (
          <p role="alert" className="rounded-md bg-bad/10 px-3 py-2 text-body-sm text-bad">
            {call.error.message}
          </p>
        )}

        {call.needsAudioResume && (
          <Button variant="outline" onClick={call.resumeAudio}>
            <SpeakerHighIcon aria-hidden="true" className="size-4" />
            Tap to hear the agent
          </Button>
        )}

        <div className="flex items-center gap-3">
          {!call.isActive ? (
            <Button onClick={call.start} disabled={call.state === "connecting"}>
              <PhoneIcon aria-hidden="true" className="size-4" />
              {call.state === "ended" || call.state === "error" ? "Call again" : "Start call"}
            </Button>
          ) : (
            <>
              <Button
                variant="outline"
                aria-pressed={call.isMuted}
                onClick={call.toggleMute}
                aria-label={call.isMuted ? "Unmute microphone" : "Mute microphone"}
              >
                {call.isMuted ? (
                  <MicrophoneSlashIcon aria-hidden="true" className="size-4" />
                ) : (
                  <MicrophoneIcon aria-hidden="true" className="size-4" />
                )}
                {call.isMuted ? "Unmute" : "Mute"}
              </Button>
              <Button variant="destructive" onClick={call.end}>
                <PhoneDisconnectIcon aria-hidden="true" className="size-4" />
                End call
              </Button>
            </>
          )}
        </div>
      </main>

      <footer className="border-t border-line px-4 py-2 text-center text-hint text-muted-foreground">
        Powered by Avintra
      </footer>
    </div>
  );
};

const SetupIssue = ({ issue }: { issue: string }) => (
  <div className="grid h-dvh place-items-center bg-surface px-6 text-center">
    <div className="space-y-2">
      <p role="alert" className="text-body font-semibold text-ink">
        Voice assistant unavailable
      </p>
      <p className="text-body-sm text-muted-foreground">{issue}</p>
    </div>
  </div>
);

export const VoiceWidgetApp = () => {
  const [bootstrap] = useState(readWidgetBootstrap);
  if (!bootstrap.config)
    return <SetupIssue issue={bootstrap.issue ?? "Configuration is missing."} />;
  return <WidgetCall config={bootstrap.config} />;
};
