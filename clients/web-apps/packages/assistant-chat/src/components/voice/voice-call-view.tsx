import { Switch } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { Popover, PopoverContent, PopoverTrigger } from "@avplatform/ui/popover";
import { ScrollArea } from "@avplatform/ui/scroll";
import {
  ChatCircleTextIcon,
  MicrophoneIcon,
  MicrophoneSlashIcon,
  PhoneDisconnectIcon,
  PhoneIcon,
  SlidersHorizontalIcon,
  SpeakerHighIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";

import { useStickToBottom } from "../../hooks/useStickToBottom.hook";
import {
  VOICE_CALL_STATE_LABELS,
  VOICE_CONSENT_LABELS,
  VOICE_NOISE_FILTER_LABELS,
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
  <span className="inline-flex h-6 items-center gap-1.5 rounded-full bg-surface px-2.5 font-mono text-[13px] tabular-nums text-ink-2 ring-1 ring-inset ring-line">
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
  /**
   * `panel` is the Studio test console, `stage` its full-width layout during a call,
   * and `full` the Workspace call screen.
   */
  variant?: "panel" | "stage" | "full";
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
  // Latency details stay hidden until the user opts in, and reset on every new call.
  const [showLatencyDetails, setShowLatencyDetails] = useState(false);
  const latencyId = useId();
  const isFull = variant === "full";
  const isStage = variant === "stage";
  const isPanel = variant === "panel";

  const runningToolKey = findRunningToolKey(call.turns[call.turns.length - 1]);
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
  const hasTurns = call.turns.length > 0;
  const isReview = isPanel && hasTurns && !call.isActive;
  // The orb and phase track already show connecting, muted and the three phases, so the panel
  // drops their words. Reconnecting, ended and any explicit status label still show.
  const isOrbStateVisible =
    call.isMuted ||
    call.state === "connecting" ||
    call.state === "listening" ||
    call.state === "thinking" ||
    call.state === "speaking";
  const showsStatusLabel =
    isFull || !call.isActive || call.isReconnecting || !isOrbStateVisible || !!statusLabel;
  const showsInactivityPrompt = isCallInactive(call.isActive, call.state, call.turns, call.callMs);

  useSpaceToMute(call.isActive, call.toggleMute);
  const { sectionRef, muteRef, startRef } = useCallFocus(call.isActive);
  const { scrollerRef, contentRef } = useStickToBottom();

  useEffect(() => {
    if (runningToolKey) sfx.playToolCallCue(call.toolCallCueUrl);
  }, [runningToolKey, call.toolCallCueUrl, sfx]);

  useEffect(() => {
    if (call.isActive && call.ambienceUrl) sfx.startAmbience(call.ambienceUrl);
    else sfx.stopAmbience();
    return () => sfx.stopAmbience();
  }, [call.isActive, call.ambienceUrl, sfx]);

  const canvasDots = (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(var(--canvas-grid)_1.2px,transparent_1.2px)] [background-size:14px_14px] [mask-image:radial-gradient(ellipse_closest-side_at_50%_42%,#000_35%,transparent)]"
    />
  );

  const status = (
    <>
      <VoiceOrb
        state={call.state}
        isMuted={call.isMuted}
        size="lg"
        readAudioBands={call.readAudioBands}
      />
      <div className="flex flex-col items-center gap-2">
        {showsStatusLabel && (
          <span className="text-heading font-semibold text-ink">{shownStatusLabel}</span>
        )}
        {showsCallTime && (
          <CallClock
            callMs={call.callMs}
            isActive={call.isActive}
            isReconnecting={call.isReconnecting}
          />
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
          <span aria-hidden="true" className="size-1.5 rounded-full bg-live" />A person is handling
          this call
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
      {!isFull && call.isActive && <VoicePhaseTrack state={call.state} isMuted={call.isMuted} />}
    </>
  );

  const notices = (
    <>
      {call.error && (
        <div
          role="alert"
          className={cn(
            "flex items-start gap-2.5 rounded-xl border border-bad/30 bg-bad/[0.06] px-3.5 py-2.5 text-hint text-ink",
            isStage || isPanel ? "w-full max-w-sm" : "mt-1",
          )}
        >
          <WarningCircleIcon
            aria-hidden="true"
            weight="fill"
            className="mt-px size-4 shrink-0 text-bad"
          />
          <span className="min-w-0 flex-1">{call.error.message}</span>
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
            "rounded-xl border px-3.5 py-2.5 text-hint text-ink",
            call.escalation.phase === "failed" || call.escalation.phase === "declined"
              ? "border-bad/30 bg-bad/[0.06]"
              : "border-line bg-sunken",
            isStage || isPanel ? "w-full max-w-sm" : "mt-1",
          )}
        >
          {formatVoiceEscalationStatus(call.escalation)}
        </p>
      )}
      {showsInactivityPrompt && (
        <p
          role="status"
          className={cn(
            "rounded-xl border border-line bg-sunken px-3.5 py-2.5 text-center text-hint text-ink",
            isStage || isPanel ? "w-full max-w-sm" : "mt-1",
          )}
        >
          Are you still there? Try speaking to continue.
        </p>
      )}
    </>
  );

  const emptyTranscript = isStage && !hasTurns && !call.error && (
    <div className="flex min-h-0 flex-1 items-center justify-center px-6 py-6">
      <div className="mx-auto flex max-w-sm flex-col items-center gap-3 text-center">
        <span className="flex size-12 items-center justify-center rounded-2xl bg-primary/10 text-primary-text ring-1 ring-inset ring-primary/20">
          <ChatCircleTextIcon aria-hidden="true" weight="duotone" className="size-6" />
        </span>
        <div className="flex flex-col gap-1">
          <p className="text-body font-semibold text-ink">Waiting for the conversation</p>
          <p className="text-body-sm text-muted-foreground">
            Your words and the agent&apos;s replies appear here as captions, with tool steps marked
            as they run.
          </p>
        </div>
      </div>
    </div>
  );

  const idleCopy = (
    <div className="mx-auto flex max-w-sm flex-col items-center gap-1 px-6 text-center">
      {idleTitle && <p className="text-body font-semibold text-ink">{idleTitle}</p>}
      {idleDescription && <p className="text-hint text-muted-foreground">{idleDescription}</p>}
      {idleAction && <div className="mt-3">{idleAction}</div>}
    </div>
  );

  const transcript = emptyTranscript || (
    <ScrollArea
      type="hover"
      className="min-h-0 min-w-0 flex-1"
      viewportRef={scrollerRef}
      viewportClassName={cn(
        isStage ? "py-6" : isFull ? "py-4" : "px-4 py-4",
        hasTurns && [TRANSCRIPT_FADE, "pb-6"],
      )}
    >
      <div ref={contentRef} className={cn(isStage && "mx-auto w-full max-w-3xl px-6")}>
        {hasTurns ? (
          <VoiceCaptions
            turns={call.turns}
            agentName={agentName}
            showLatency={showDiagnostics && showLatencyDetails}
            size={isFull ? "lg" : "md"}
          />
        ) : call.error ? null : (
          idleCopy
        )}
      </div>
    </ScrollArea>
  );

  const consentPill = call.isActive && audioConsent && (
    <p
      className="inline-flex items-center gap-2 rounded-full bg-sunken px-3 py-1 text-hint text-ink-2 ring-1 ring-inset ring-line"
      aria-live="polite"
    >
      <span
        aria-hidden="true"
        className={cn("size-1.5 shrink-0 rounded-full", CONSENT_DOTS[audioConsent.decision])}
      />
      {VOICE_CONSENT_LABELS[audioConsent.decision]}
    </p>
  );

  const muteHint = call.isActive && (
    <span className="hidden text-2xs text-muted-foreground sm:inline">
      <kbd className="rounded border border-line bg-surface px-1.5 py-px font-mono text-[10.5px] text-ink-2 shadow-[inset_0_-1px_0_var(--line)]">
        Space
      </kbd>{" "}
      to mute
    </span>
  );

  const controls = (
    <div className="flex flex-wrap items-center justify-center gap-2">
      {call.needsAudioResume && (
        <Button
          variant="secondary"
          size="lg"
          className="h-12 rounded-full px-5"
          onClick={call.resumeAudio}
        >
          <SpeakerHighIcon aria-hidden="true" className="mr-1.5 size-4" />
          Resume audio
        </Button>
      )}
      {call.isActive ? (
        <div className="flex items-center gap-1.5 rounded-full border border-line bg-surface p-1.5 shadow-[0_10px_30px_-14px_rgb(0_0_0/0.35)]">
          <Button
            ref={muteRef}
            variant="ghost"
            size="icon"
            aria-label="Mute"
            aria-pressed={call.isMuted}
            onClick={call.toggleMute}
            className={cn(
              "size-12 rounded-full",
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
          <Button
            variant="destructive"
            size="lg"
            className="h-12 rounded-full px-6"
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
          onClick={() => {
            setShowLatencyDetails(false);
            call.start();
          }}
          className="h-12 rounded-full px-6 shadow-[0_10px_24px_-10px_color-mix(in_srgb,var(--primary)_80%,transparent)] disabled:shadow-none"
        >
          <PhoneIcon aria-hidden="true" weight="fill" className="mr-1.5 size-4" />
          {isReview ? "Start another call" : "Start call"}
        </Button>
      )}
    </div>
  );

  const callCentre = (
    <div className="relative isolate flex min-h-0 flex-1 overflow-y-auto">
      {canvasDots}
      <div className="m-auto flex flex-col items-center gap-5 px-6 py-6">
        {status}
        {isPanel && !hasTurns && !call.error && idleCopy}
        {notices}
      </div>
    </div>
  );

  const footer = (
    <div
      className={cn(
        "flex shrink-0 flex-col items-center gap-2.5",
        isFull ? "pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-3" : "px-6 pb-6 pt-3",
      )}
    >
      {consentPill}
      {controls}
      {muteHint}
    </div>
  );

  return (
    <section
      ref={sectionRef}
      aria-label={`Voice call with ${agentName}`}
      className={cn(
        "flex h-full min-h-0",
        isStage
          ? "flex-col duration-300 animate-in fade-in-0 motion-reduce:animate-none md:flex-row"
          : "flex-col",
        isFull ? "bg-bg" : "bg-surface",
        className,
      )}
    >
      {!isStage && header}

      <p className="sr-only" aria-live="polite">
        {shownStatusLabel}
      </p>
      <p className="sr-only" aria-live="polite">
        {lastFinalCaption}
      </p>

      {isStage ? (
        <>
          <div className="flex min-h-0 shrink-0 flex-col border-b border-line max-md:max-h-[60%] md:w-[clamp(16rem,35%,32rem)] md:border-b-0 md:border-r">
            {header}
            {callCentre}
            {footer}
          </div>
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            {showDiagnostics && (
              <div className="flex shrink-0 justify-end px-4 pt-3">
                <Popover>
                  <PopoverTrigger asChild>
                    <Button variant="ghost" size="icon" aria-label="Call preferences">
                      <SlidersHorizontalIcon aria-hidden="true" className="size-4" />
                    </Button>
                  </PopoverTrigger>
                  <PopoverContent align="end" className="w-72 p-3">
                    <div className="flex items-center justify-between gap-3 p-1">
                      <label
                        htmlFor={latencyId}
                        className="flex min-w-0 cursor-pointer flex-col gap-0.5"
                      >
                        <span className="text-hint font-medium text-ink">Response timing</span>
                        <span className="text-2xs text-muted-foreground">
                          Stage timings and target status for each turn
                        </span>
                      </label>
                      <Switch
                        id={latencyId}
                        size="sm"
                        checked={showLatencyDetails}
                        onCheckedChange={setShowLatencyDetails}
                      />
                    </div>
                  </PopoverContent>
                </Popover>
              </div>
            )}
            {transcript}
            {showDiagnostics && call.connectionTiming && (
              <div className="flex shrink-0 items-center justify-between gap-3 border-t border-line bg-sunken px-4 py-2.5">
                <span className="text-label uppercase text-muted-foreground">Connection</span>
                <span className="font-mono text-[11px]/4 text-muted-foreground">
                  {call.connectionTiming.totalMs !== null
                    ? `${Math.round(call.connectionTiming.totalMs)} ms`
                    : "—"}
                </span>
              </div>
            )}
            {showDiagnostics && call.noiseFilterStatus !== null && (
              <div className="flex shrink-0 items-center justify-between gap-3 border-t border-line bg-sunken px-4 py-2.5">
                <span className="text-label uppercase text-muted-foreground">
                  Noise cancellation
                </span>
                <span className="font-mono text-[11px]/4 text-muted-foreground">
                  {VOICE_NOISE_FILTER_LABELS[call.noiseFilterStatus]}
                </span>
              </div>
            )}
          </div>
        </>
      ) : isPanel ? (
        <div className="flex min-h-0 flex-1 flex-col">
          {isReview ? transcript : callCentre}
          {footer}
        </div>
      ) : (
        <div className="mx-auto flex min-h-0 w-full max-w-2xl flex-1 flex-col px-4">
          <div
            aria-hidden="true"
            className={cn(
              "shrink basis-0 transition-[flex-grow] duration-500 ease-out motion-reduce:transition-none",
              hasTurns ? "grow-0" : "grow",
            )}
          />

          <div className="relative isolate flex shrink-0 flex-col items-center gap-3 pb-5 pt-8 sm:pt-10">
            {canvasDots}
            {status}
          </div>

          {notices}
          {transcript}
          {footer}
        </div>
      )}
    </section>
  );
};
