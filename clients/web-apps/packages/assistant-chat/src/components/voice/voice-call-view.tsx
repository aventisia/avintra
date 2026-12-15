import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { Tooltip } from "@avplatform/ui/tooltip";
import {
  GaugeIcon,
  MicrophoneIcon,
  MicrophoneSlashIcon,
  PhoneDisconnectIcon,
  PhoneIcon,
  SpeakerHighIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import { type ReactNode, useEffect, useRef, useState } from "react";

import {
  VOICE_CALL_STATE_LABELS,
  VOICE_CONSENT_LABELS,
  formatVoiceEscalationStatus,
  formatVoiceHandoverStatus,
} from "../../lib/voice-call-labels";
import { createVoiceSfx } from "../../lib/voice-sfx";
import type {
  VoiceCallController,
  VoiceCaptionTurn,
  VoiceConsentDecision,
} from "../../types/voice-call.type";
import { VoiceCaptions } from "./voice-captions";
import { VoiceLatencyStrip, VoiceStageBar } from "./voice-latency-strip";
import { VoiceOrb } from "./voice-orb";
import { VoicePhaseTrack } from "./voice-phase-track";

const TEXT_ENTRY_SELECTOR =
  "input, textarea, select, button, [contenteditable='true'], [role='combobox']";

const CONSENT_DOTS: Record<VoiceConsentDecision, string> = {
  pending: "bg-warn",
  unclear: "bg-warn",
  granted: "bg-bad animate-pulse motion-reduce:animate-none",
  declined: "bg-line-strong",
  withdrawn: "bg-line-strong",
  expired: "bg-line-strong",
  grant_failed: "bg-warn",
};

const TRANSCRIPT_FADE =
  "[mask-image:linear-gradient(to_bottom,transparent,#000_1.25rem,#000_calc(100%-1.25rem),transparent)]";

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

const CallClock = ({
  callMs,
  isActive,
  isReconnecting,
}: {
  callMs: number;
  isActive: boolean;
  isReconnecting: boolean;
}) => (
  <span className="inline-flex h-6 items-center gap-1.5 rounded-full bg-surface px-2.5 font-mono text-[11.5px] tabular-nums text-ink-2 ring-1 ring-inset ring-line">
    <span aria-hidden="true" className="relative flex size-1.5">
      {isActive && !isReconnecting && (
        <span className="absolute inset-0 animate-ping rounded-full bg-ok/60 motion-reduce:hidden" />
      )}
      <span
        className={cn(
          "relative size-1.5 rounded-full",
          isReconnecting ? "bg-warn" : isActive ? "bg-ok" : "bg-line-strong",
        )}
      />
    </span>
    {formatCallTime(callMs)}
  </span>
);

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
  const hasTurns = call.turns.length > 0;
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
          aria-hidden="true"
          className={cn(
            "shrink basis-0 transition-[flex-grow] duration-500 ease-out motion-reduce:transition-none",
            hasTurns ? "grow-0" : "grow",
          )}
        />

        <div
          className={cn(
            "relative isolate flex shrink-0 flex-col items-center gap-3",
            isFull ? "pb-5 pt-8 sm:pt-10" : "px-4 pb-4 pt-6",
          )}
        >
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(var(--canvas-grid)_1.2px,transparent_1.2px)] [background-size:14px_14px] [mask-image:radial-gradient(ellipse_closest-side_at_50%_42%,#000_35%,transparent)]"
          />
          <VoiceOrb state={call.state} isMuted={call.isMuted} size={isFull ? "lg" : "md"} />
          <div className="flex flex-col items-center gap-2">
            <span className={cn("font-semibold text-ink", isFull ? "text-heading" : "text-body")}>
              {shownStatusLabel}
            </span>
            {showsCallTime && (
              <CallClock
                callMs={call.callMs}
                isActive={call.isActive}
                isReconnecting={call.isReconnecting}
              />
            )}
          </div>
          {!isFull && call.isActive && call.state !== "transferred" && (
            <VoicePhaseTrack state={call.state} isMuted={call.isMuted} />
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
              "flex items-start gap-2.5 rounded-xl border border-bad/30 bg-bad/[0.06] px-3.5 py-2.5 text-hint text-ink",
              isFull ? "mt-1" : "mx-4 mt-1",
            )}
          >
            <WarningCircleIcon
              aria-hidden="true"
              weight="fill"
              className="mt-px size-4 shrink-0 text-bad"
            />
            <span className="min-w-0 flex-1">{call.error.message}</span>
            {call.error.retryable && !call.isActive && (
              <Button
                variant="secondary"
                size="sm"
                className="shrink-0"
                onClick={call.start}
              >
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

        <div
          className={cn(
            "min-h-0 flex-1 overflow-y-auto",
            isFull ? "py-4" : "px-4 py-4",
            hasTurns && [TRANSCRIPT_FADE, "pb-6"],
          )}
        >
          {hasTurns ? (
            <VoiceCaptions
              turns={call.turns}
              agentName={agentName}
              showLatency={showDiagnostics}
              size={isFull ? "lg" : "md"}
            />
          ) : call.error ? null : (
            <div className="mx-auto flex max-w-sm flex-col items-center gap-1 px-6 text-center">
              {idleTitle && <p className="text-body font-semibold text-ink">{idleTitle}</p>}
              {idleDescription && (
                <p className="text-hint text-muted-foreground">{idleDescription}</p>
              )}
              {idleAction && <div className="mt-3">{idleAction}</div>}
            </div>
          )}
        </div>

        {showDiagnostics && call.connectionTiming && (
          <div className="flex items-center justify-between gap-3 border-t border-line bg-sunken/70 px-4 py-2.5">
            <span className="font-mono text-label uppercase text-muted-foreground">Connection</span>
            <span className="font-mono text-[11px]/4 text-muted-foreground">
              {call.connectionTiming.totalMs !== null
                ? `${Math.round(call.connectionTiming.totalMs)} ms`
                : "—"}
            </span>
          </div>
        )}
        {showDiagnostics && lastTimedTurn?.latency && (
          <div className="flex flex-col gap-2 border-t border-line bg-sunken/70 px-4 py-2.5">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
              <span className="flex items-center gap-1.5 font-mono text-label uppercase text-muted-foreground">
                <GaugeIcon aria-hidden="true" className="size-3.5" />
                Last turn
              </span>
              <VoiceLatencyStrip
                latency={lastTimedTurn.latency}
                heardMs={lastTimedTurn.heardMs ?? null}
              />
            </div>
            <VoiceStageBar latency={lastTimedTurn.latency} />
          </div>
        )}

        <div
          className={cn(
            "flex flex-col items-center gap-2.5",
            isFull ? "pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-3" : "px-4 pb-4 pt-3",
          )}
        >
          {call.isActive && audioConsent && (
            <p
              className="inline-flex items-center gap-2 rounded-full bg-sunken px-3 py-1 text-hint text-ink-2 ring-1 ring-inset ring-line"
              aria-live="polite"
            >
              <span
                aria-hidden="true"
                className={cn(
                  "size-1.5 shrink-0 rounded-full",
                  CONSENT_DOTS[audioConsent.decision],
                )}
              />
              {VOICE_CONSENT_LABELS[audioConsent.decision]}
            </p>
          )}
          <div className="flex flex-wrap items-center justify-center gap-2">
            {call.needsAudioResume && (
              <Button
                variant="secondary"
                size={isFull ? "lg" : "default"}
                className={cn("rounded-full", isFull ? "h-12 px-5" : "h-10 px-4")}
                onClick={call.resumeAudio}
              >
                <SpeakerHighIcon aria-hidden="true" className="mr-1.5 size-4" />
                Resume audio
              </Button>
            )}
            {call.isActive ? (
              <div className="flex items-center gap-1.5 rounded-full border border-line bg-surface p-1.5 shadow-[0_10px_30px_-14px_rgb(0_0_0/0.35)]">
                <Tooltip content={call.isMuted ? "Unmute" : "Mute"} shortcut="Space" side="top">
                  <Button
                    ref={muteRef}
                    variant="ghost"
                    size="icon"
                    aria-label="Mute"
                    aria-pressed={call.isMuted}
                    onClick={call.toggleMute}
                    className={cn(
                      "rounded-full",
                      isFull ? "size-12" : "size-10",
                      call.isMuted
                        ? "bg-bad/10 text-bad hover:bg-bad/15 hover:text-bad"
                        : "bg-sunken text-ink hover:bg-hover",
                    )}
                  >
                    {call.isMuted ? (
                      <MicrophoneSlashIcon aria-hidden="true" weight="fill" className="size-5" />
                    ) : (
                      <MicrophoneIcon aria-hidden="true" weight="fill" className="size-5" />
                    )}
                  </Button>
                </Tooltip>
                <Button
                  variant="destructive"
                  size={isFull ? "lg" : "default"}
                  className={cn("rounded-full", isFull ? "h-12 px-6" : "h-10 px-5")}
                  onClick={call.end}
                >
                  <PhoneDisconnectIcon aria-hidden="true" weight="fill" className="mr-1.5 size-4" />
                  End call
                </Button>
              </div>
            ) : (
              <Button
                ref={startRef}
                size="lg"
                disabled={startDisabled}
                onClick={call.start}
                className={cn(
                  "rounded-full px-6 shadow-[0_10px_24px_-10px_color-mix(in_srgb,var(--primary)_80%,transparent)] disabled:shadow-none",
                  isFull ? "h-12" : "h-11",
                )}
              >
                <PhoneIcon aria-hidden="true" weight="fill" className="mr-1.5 size-4" />
                {call.state === "ended" ? "Start voice call" : "Start call"}
              </Button>
            )}
          </div>
          {call.isActive && (
            <span className="hidden text-2xs text-muted-foreground sm:inline">
              <kbd className="rounded border border-line bg-surface px-1.5 py-px font-mono text-[10.5px] text-ink-2 shadow-[inset_0_-1px_0_var(--line)]">
                Space
              </kbd>{" "}
              to mute
            </span>
          )}
        </div>
      </div>
    </section>
  );
};
