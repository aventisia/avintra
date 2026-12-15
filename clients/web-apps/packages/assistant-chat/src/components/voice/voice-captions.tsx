import { IconTile } from "@avplatform/ui/icon-tile";
import { cn } from "@avplatform/ui/lib";
import { formatTimeOfDay } from "@avplatform/ui/utils";
import {
  CircleNotchIcon,
  SparkleIcon,
  UserIcon,
  WaveformIcon,
  WrenchIcon,
} from "@phosphor-icons/react";
import { memo, useEffect, useLayoutEffect, useRef } from "react";

import type {
  VoiceCaptionTurn,
  VoiceHandoverState,
  VoiceToolCall,
} from "../../types/voice-call.type";
import { VoiceDots } from "./voice-activity-marks";
import { VoiceLatencyStrip } from "./voice-latency-strip";

const CHIP_CLASS =
  "inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-[11.5px] text-ink-2 ring-1 ring-inset";

const BUBBLE_STYLES = {
  agent:
    "rounded-tl-md bg-[color-mix(in_srgb,var(--primary)_6%,var(--surface))] ring-[color-mix(in_srgb,var(--primary)_16%,transparent)]",
  caller: "rounded-tr-md bg-sunken ring-line",
  interim:
    "rounded-tr-md bg-transparent ring-0 outline-dashed outline-1 -outline-offset-1 outline-line-strong/50",
} as const;

const VoiceHandoverDivider = ({ handover }: { handover: VoiceHandoverState }) => {
  const from = handover.from.name || "the previous agent";
  const to = handover.to.name || "the manager";
  const attempt = handover.attempt ?? 0;
  const text =
    handover.phase === "started"
      ? `Handing over from ${from} to ${to}…`
      : handover.phase === "completed"
        ? `${from} handed over to ${to}`
        : handover.phase === "expired"
          ? `The handover to ${to} timed out`
          : handover.phase === "reask"
            ? handover.question ||
              (attempt > 1
                ? `Still confirming handover to ${to} (attempt ${attempt})…`
                : `Confirm the handover to ${to}…`)
            : `Handover to ${to} failed; ${from} continues`;

  const isFailure = handover.phase === "failed";
  return (
    <div
      className={cn(
        "flex items-center gap-2 text-2xs uppercase tracking-wide",
        isFailure ? "text-danger-text" : "text-muted-foreground",
      )}
    >
      <span aria-hidden="true" className="h-px flex-1 bg-line" />
      <span role={isFailure ? "alert" : "status"}>{text}</span>
      <span aria-hidden="true" className="h-px flex-1 bg-line" />
    </div>
  );
};

const VoiceToolChip = ({ tool }: { tool: VoiceToolCall }) => (
  <span
    className={cn(
      CHIP_CLASS,
      "bg-[color-mix(in_srgb,#0d9488_8%,var(--surface))] font-mono ring-[color-mix(in_srgb,#0d9488_24%,transparent)]",
    )}
  >
    {tool.isRunning ? (
      <CircleNotchIcon
        aria-hidden="true"
        className="size-3 animate-spin text-[color-mix(in_srgb,#0d9488_80%,var(--ink))] motion-reduce:animate-none"
      />
    ) : (
      <WrenchIcon
        aria-hidden="true"
        className="size-3 text-[color-mix(in_srgb,#0d9488_80%,var(--ink))]"
      />
    )}
    {tool.name}
    <span className="text-muted-foreground">
      {tool.isRunning
        ? "running…"
        : tool.durationMs !== undefined
          ? `${tool.durationMs} ms`
          : "called"}
    </span>
  </span>
);

const VoiceTurnTime = memo(function VoiceTurnTime({ createdAt }: { createdAt: string }) {
  const date = new Date(createdAt);
  if (Number.isNaN(date.getTime()) || date.getUTCFullYear() <= 1) return null;

  return (
    <>
      <span aria-hidden="true" className="text-line-strong">
        —
      </span>
      <time
        dateTime={date.toISOString()}
        title={date.toLocaleString()}
        className="text-2xs tabular-nums text-muted-foreground"
      >
        {formatTimeOfDay(date)}
      </time>
    </>
  );
});

const VoiceSkillChip = ({ name }: { name: string }) => (
  <span className={cn(CHIP_CLASS, "bg-primary/[0.07] ring-primary/20")}>
    <SparkleIcon aria-hidden="true" weight="fill" className="size-3 text-primary-text" />
    Using skill: {name}
  </span>
);

export type VoiceCaptionsProps = {
  turns: VoiceCaptionTurn[];
  agentName?: string;
  callerName?: string;
  showLatency?: boolean;
  size?: "md" | "lg";
  className?: string;
  /** Turn currently being played back, when the call recording is available. */
  activeTurnId?: string;
};

/** Live captions; caller words still being transcribed render in italics. */
export const VoiceCaptions = memo(function VoiceCaptions({
  turns,
  agentName = "Agent",
  callerName = "You",
  showLatency,
  size = "md",
  className,
  activeTurnId,
}: VoiceCaptionsProps) {
  const endRef = useRef<HTMLDivElement>(null);
  const isAtBottomRef = useRef(true);
  const lastTurn = turns[turns.length - 1];

  useEffect(() => {
    const end = endRef.current;
    if (!end || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(([entry]) => {
      isAtBottomRef.current = entry.isIntersecting;
    });
    observer.observe(end);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    if (isAtBottomRef.current) endRef.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length, lastTurn?.text, lastTurn?.toolCalls?.length, lastTurn?.skillCalls?.length]);

  return (
    <div className={cn("flex flex-col", size === "lg" ? "gap-6" : "gap-5", className)}>
      {turns.map((turn) => {
        const isActive = turn.id === activeTurnId;
        const handoverOnly =
          turn.handover !== undefined &&
          !turn.text &&
          !turn.toolCalls?.length &&
          !turn.skillCalls?.length;
        const isAgent = turn.speaker === "agent";
        return (
          <div
            key={turn.id}
            aria-current={isActive ? "true" : undefined}
            className={cn(
              "flex flex-wrap gap-2.5 duration-300 animate-in fade-in-0 slide-in-from-bottom-1 motion-reduce:animate-none",
              !isAgent && "flex-row-reverse",
              isActive &&
                "-mx-2 rounded-xl bg-primary/[0.04] px-2 py-2 ring-1 ring-inset ring-primary/20",
            )}
          >
            {turn.handover ? (
              <div className="w-full">
                <VoiceHandoverDivider handover={turn.handover} />
              </div>
            ) : null}
            {handoverOnly ? null : (
              <>
                <IconTile
                  Icon={isAgent ? WaveformIcon : UserIcon}
                  size="sm"
                  tone={isAgent ? "primary" : "neutral"}
                  className="rounded-full"
                />

                <div
                  className={cn(
                    "flex min-w-0 max-w-[85%] flex-col gap-1.5",
                    !isAgent && "items-end",
                  )}
                >
                  <div className="flex h-7 items-center gap-2">
                    <span className="font-mono text-label uppercase text-muted-foreground">
                      {isAgent ? agentName : callerName}
                    </span>
                    {turn.createdAt ? <VoiceTurnTime createdAt={turn.createdAt} /> : null}
                  </div>

                  {turn.skillCalls?.length ? (
                    <div className="flex flex-wrap gap-1.5">
                      {turn.skillCalls.map((skill, index) => (
                        <VoiceSkillChip key={`${skill}-${index}`} name={skill} />
                      ))}
                    </div>
                  ) : null}

                  {turn.toolCalls?.length ? (
                    <div className="flex flex-wrap gap-1.5">
                      {turn.toolCalls.map((tool, index) => (
                        <VoiceToolChip key={`${tool.name}-${index}`} tool={tool} />
                      ))}
                    </div>
                  ) : null}

                  {turn.text ? (
                    <p
                      className={cn(
                        "rounded-2xl ring-1 ring-inset",
                        size === "lg"
                          ? "px-4 py-2.5 text-[17px]/7 sm:text-[19px]/8"
                          : "px-3.5 py-2 text-body",
                        turn.isInterim
                          ? ["italic text-muted-foreground", BUBBLE_STYLES.interim]
                          : ["text-ink", BUBBLE_STYLES[turn.speaker]],
                      )}
                    >
                      {turn.text}
                      {turn.isInterim ? (
                        <VoiceDots className="ml-2 gap-[3px] align-middle" dotClassName="size-1" />
                      ) : null}
                    </p>
                  ) : null}

                  {showLatency && turn.latency ? (
                    <VoiceLatencyStrip latency={turn.latency} className="mt-0.5" />
                  ) : null}
                </div>
              </>
            )}
          </div>
        );
      })}
      <div ref={endRef} />
    </div>
  );
});
