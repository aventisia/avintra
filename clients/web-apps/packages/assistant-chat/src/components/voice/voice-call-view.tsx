import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import {
  MicrophoneIcon,
  MicrophoneSlashIcon,
  PhoneDisconnectIcon,
  PhoneIcon,
  SpeakerHighIcon,
} from "@phosphor-icons/react";
import { type ReactNode, useEffect, useRef, useState } from "react";

import {
  VOICE_CALL_STATE_LABELS,
  VOICE_CONSENT_LABELS,
  formatVoiceEscalationStatus,
  formatVoiceHandoverStatus,
} from "../../lib/voice-call-labels";
import { createVoiceSfx } from "../../lib/voice-sfx";
import type { VoiceCallController, VoiceCaptionTurn } from "../../types/voice-call.type";
import { VoiceCaptions } from "./voice-captions";
import { VoiceLatencyStrip } from "./voice-latency-strip";
import { VoiceOrb } from "./voice-orb";

const TEXT_ENTRY_SELECTOR =
  "input, textarea, select, button, [contenteditable='true'], [role='combobox']";

const formatCallTime = (ms: number) => {
  const totalSeconds = Math.floor(ms / 1000);
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, "0")}`;
};

const findRunningToolKey = (turn?: VoiceCaptionTurn) => {
  const tool = turn?.toolCalls?.find((call) => call.isRunning);
  return tool && turn ? `${turn.id}:${tool.name}` : null;
};

const findLastTimedTurn = (turns: VoiceCaptionTurn[]) =>
  [...turns].reverse().find((turn) => turn.latency);

const findLastFinalCaption = (turns: VoiceCaptionTurn[], agentName: string) => {
  const turn = [...turns].reverse().find((candidate) => !candidate.isInterim && candidate.text);
  if (!turn) return "";
  if (turn.speaker !== "agent") return `You: ${turn.text}`;
  return `${turn.agent?.name || agentName}: ${turn.text}`;
};

const INACTIVITY_PROMPT_MS = 45_000;

const isCallInactive = (
  isActive: boolean,
  state: string,
  turns: VoiceCaptionTurn[],
  callMs: number,
) => {
  if (!isActive || state !== "listening" || callMs < INACTIVITY_PROMPT_MS) return false;
  const last = [...turns].reverse().find((turn) => !turn.isInterim && turn.text);
  if (!last?.createdAt) return turns.length === 0;
  return Date.now() - Date.parse(last.createdAt) > INACTIVITY_PROMPT_MS;
};

/** Moves focus to Mute when a call starts and back to Start when it ends, unless focus is elsewhere. */
const useCallFocus = (isActive: boolean) => {
  const sectionRef = useRef<HTMLElement>(null);
  const muteRef = useRef<HTMLButtonElement>(null);
  const startRef = useRef<HTMLButtonElement>(null);
  const wasActiveRef = useRef(isActive);

  useEffect(() => {
    if (wasActiveRef.current === isActive) return;
    wasActiveRef.current = isActive;
    const focused = document.activeElement;
    const ownsFocus =
      !focused || focused === document.body || !!sectionRef.current?.contains(focused);
    if (ownsFocus) (isActive ? muteRef : startRef).current?.focus();
  }, [isActive]);

  return { sectionRef, muteRef, startRef };
};

/** Toggles mute with Space unless focus is on a control that already uses the key. */
const useSpaceToMute = (isActive: boolean, toggleMute: () => void) => {
  useEffect(() => {
    if (!isActive) return;

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.code !== "Space" || event.repeat) return;
      if (event.target instanceof Element && event.target.closest(TEXT_ENTRY_SELECTOR)) return;
      event.preventDefault();
      toggleMute();
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isActive, toggleMute]);
};

export type VoiceCallViewProps = {
  call: VoiceCallController;
  agentName: string;
  /** `panel` is the Studio test console; `full` is the Workspace call screen. */
  variant?: "panel" | "full";
  header?: ReactNode;
  idleTitle?: string;
  idleDescription?: string;
  /** Shown under the idle text, e.g. a link to what blocks the call. */
  idleAction?: ReactNode;
  /** Shows per-turn timing. */
  showDiagnostics?: boolean;
  /** Blocks starting a new call; an in-progress call stays controllable. */
  startDisabled?: boolean;
  /** Overrides the state label, e.g. for a step before the call connects. */
  statusLabel?: string;
  className?: string;
};

/** Live voice call screen: orb, captions, audio recovery, and call controls. */
export const VoiceCallView = ({
  call,
  agentName,
  variant = "panel",
  header,
  idleTitle,
  idleDescription,
  idleAction,
  showDiagnostics,
  startDisabled,
  statusLabel,
  className,
}: VoiceCallViewProps) => {
  const [sfx] = useState(createVoiceSfx);
  const isFull = variant === "full";

  const runningToolKey = findRunningToolKey(call.turns[call.turns.length - 1]);
  const lastTimedTurn = findLastTimedTurn(call.turns);
  const audioConsent = call.consents.audio_recording;
  const lastFinalCaption = findLastFinalCaption(call.turns, agentName);
  const activeAgentName = call.activeAgent?.name || agentName;
  const shownStatusLabel =
    statusLabel ??
    (call.isReconnecting
      ? "Reconnecting…"
      : call.isMuted && call.isActive
        ? "Muted"
        : VOICE_CALL_STATE_LABELS[call.state]);
  // The clock starts with connecting, so the timer is hidden only when no call time exists.
  const showsCallTime =
    call.state !== "idle" && call.state !== "error" && (call.state !== "ended" || call.callMs > 0);
  const showsInactivityPrompt = isCallInactive(call.isActive, call.state, call.turns, call.callMs);

  useSpaceToMute(call.isActive, call.toggleMute);
  const { sectionRef, muteRef, startRef } = useCallFocus(call.isActive);

  useEffect(() => {
    if (runningToolKey) sfx.playToolCallCue(call.toolCallCueUrl);
  }, [runningToolKey, call.toolCallCueUrl, sfx]);

  useEffect(() => {
    if (call.isActive && call.ambienceUrl) sfx.startAmbience(call.ambienceUrl);
    else sfx.stopAmbience();
    return () => sfx.stopAmbience();
  }, [call.isActive, call.ambienceUrl, sfx]);

  return (
    <section
      ref={sectionRef}
      aria-label={`Voice call with ${agentName}`}
      className={cn("flex h-full min-h-0 flex-col", isFull ? "bg-bg" : "bg-surface", className)}
    >
      {header}

      <p className="sr-only" aria-live="polite">
        {shownStatusLabel}
      </p>
      <p className="sr-only" aria-live="polite">
        {lastFinalCaption}
      </p>

      <div
        className={cn("flex min-h-0 flex-1 flex-col", isFull && "mx-auto w-full max-w-2xl px-4")}
      >
        <div
          className={cn(
            "flex flex-col items-center gap-3",
            isFull ? "pb-4 pt-8 sm:pt-12" : "border-b border-line px-4 pb-4 pt-6",
          )}
        >
          <VoiceOrb state={call.state} isMuted={call.isMuted} size={isFull ? "lg" : "md"} />
          <div className="flex flex-col items-center gap-0.5">
            <span className={cn("font-semibold text-ink", isFull ? "text-heading" : "text-body")}>
              {shownStatusLabel}
            </span>
            {showsCallTime && (
              <span className="font-mono text-[12px] tabular-nums text-muted-foreground">
                {formatCallTime(call.callMs)}
              </span>
            )}
          </div>
          {call.isActive && call.state !== "transferred" && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-sunken px-2.5 py-0.5 text-hint text-ink-2">
              <span aria-hidden="true" className="size-1.5 rounded-full bg-live" />
              Speaking with {activeAgentName}
            </span>
          )}
          {call.isActive && call.state === "transferred" && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-sunken px-2.5 py-0.5 text-hint text-ink-2">
              <span aria-hidden="true" className="size-1.5 rounded-full bg-live" />A person is
              handling this call
            </span>
          )}
          {call.handover && (
            <p
              role={call.handover.phase === "failed" ? "alert" : "status"}
              className={cn(
                "max-w-sm text-center text-hint",
                call.handover.phase === "failed" ? "text-danger-text" : "text-muted-foreground",
              )}
            >
              {formatVoiceHandoverStatus(call.handover)}
            </p>
          )}
        </div>

        {call.error && (
          <div
            role="alert"
            className={cn(
              "flex items-center justify-between gap-3 rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-hint text-ink",
              isFull ? "mt-3" : "mx-4 mt-3",
            )}
          >
            <span>{call.error.message}</span>
            {call.error.retryable && !call.isActive && (
              <Button variant="secondary" size="sm" onClick={call.start}>
                Try again
              </Button>
            )}
          </div>
        )}

        {call.escalation && (
          <p
            role={
              call.escalation.phase === "failed" || call.escalation.phase === "declined"
                ? "alert"
                : "status"
            }
            className={cn(
              "rounded-lg border px-3 py-2 text-hint",
              call.escalation.phase === "failed" || call.escalation.phase === "declined"
                ? "border-bad/40 bg-bad/10 text-ink"
                : "border-line bg-sunken text-ink",
              isFull ? "mt-3" : "mx-4 mt-3",
            )}
          >
            {formatVoiceEscalationStatus(call.escalation)}
          </p>
        )}
        {showsInactivityPrompt && (
          <p
            role="status"
            className={cn(
              "rounded-lg border border-line bg-sunken px-3 py-2 text-center text-hint text-ink",
              isFull ? "mt-3" : "mx-4 mt-3",
            )}
          >
            Are you still there? Try speaking to continue.
          </p>
        )}

        <div className={cn("min-h-0 flex-1 overflow-y-auto", isFull ? "py-4" : "px-4 py-4")}>
          {call.turns.length ? (
            <VoiceCaptions
              turns={call.turns}
              agentName={agentName}
              showLatency={showDiagnostics}
              size={isFull ? "lg" : "md"}
            />
          ) : call.error ? null : (
            <div className="flex h-full flex-col items-center justify-center gap-1 px-6 text-center">
              {idleTitle && <p className="text-body font-semibold text-ink">{idleTitle}</p>}
              {idleDescription && (
                <p className="text-hint text-muted-foreground">{idleDescription}</p>
              )}
              {idleAction && <div className="mt-2">{idleAction}</div>}
            </div>
          )}
        </div>

        {showDiagnostics && call.connectionTiming && (
          <div className="flex items-center justify-between gap-3 border-t border-line bg-sunken px-4 py-2.5">
            <span className="text-label uppercase text-muted-foreground">Connection</span>
            <span className="font-mono text-[11px]/4 text-muted-foreground">
              {call.connectionTiming.totalMs !== null
                ? `${Math.round(call.connectionTiming.totalMs)} ms`
                : "—"}
            </span>
          </div>
        )}
        {showDiagnostics && lastTimedTurn?.latency && (
          <div className="flex items-center justify-between gap-3 border-t border-line bg-sunken px-4 py-2.5">
            <span className="text-label uppercase text-muted-foreground">Last turn</span>
            <VoiceLatencyStrip
              latency={lastTimedTurn.latency}
              heardMs={lastTimedTurn.heardMs ?? null}
            />
          </div>
        )}

        <div
          className={cn(
            "flex flex-wrap items-center justify-center gap-2",
            isFull
              ? "pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-3"
              : "border-t border-line px-4 py-3",
          )}
        >
          {call.isActive && audioConsent && (
            <p className="w-full text-center text-hint text-muted-foreground" aria-live="polite">
              {VOICE_CONSENT_LABELS[audioConsent.decision]}
            </p>
          )}
          {call.needsAudioResume && (
            <Button variant="secondary" size={isFull ? "lg" : "default"} onClick={call.resumeAudio}>
              <SpeakerHighIcon aria-hidden="true" className="mr-1.5 size-4" />
              Resume audio
            </Button>
          )}
          {call.isActive ? (
            <>
              <Button
                ref={muteRef}
                variant="outline"
                size={isFull ? "lg" : "default"}
                aria-pressed={call.isMuted}
                onClick={call.toggleMute}
              >
                {call.isMuted ? (
                  <MicrophoneSlashIcon aria-hidden="true" className="mr-1.5 size-4" />
                ) : (
                  <MicrophoneIcon aria-hidden="true" className="mr-1.5 size-4" />
                )}
                Mute
              </Button>
              <Button variant="destructive" size={isFull ? "lg" : "default"} onClick={call.end}>
                <PhoneDisconnectIcon aria-hidden="true" className="mr-1.5 size-4" />
                End call
              </Button>
              <span className="ml-2 hidden text-hint text-muted-foreground sm:inline">
                <kbd className="rounded-sm border border-line bg-sunken px-1 font-mono text-[11px]">
                  Space
                </kbd>{" "}
                to mute
              </span>
            </>
          ) : (
            <Button
              ref={startRef}
              size={isFull ? "lg" : "default"}
              disabled={startDisabled}
              onClick={call.start}
            >
              <PhoneIcon aria-hidden="true" className="mr-1.5 size-4" />
              {call.state === "ended" ? "Start voice call" : "Start call"}
            </Button>
          )}
        </div>
      </div>
    </section>
  );
};
