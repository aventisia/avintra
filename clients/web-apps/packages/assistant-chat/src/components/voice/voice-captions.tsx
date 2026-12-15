import { cn } from "@avplatform/ui/lib";
import { formatTimeOfDay } from "@avplatform/ui/utils";
import { CircleNotchIcon, SparkleIcon, WrenchIcon } from "@phosphor-icons/react";
import { memo, useEffect, useLayoutEffect, useRef } from "react";

import type {
  VoiceCaptionTurn,
  VoiceHandoverState,
  VoiceToolCall,
} from "../../types/voice-call.type";
import { VoiceLatencyStrip } from "./voice-latency-strip";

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
  <span className="inline-flex h-6 items-center gap-1.5 rounded-sm border border-line bg-sunken px-2 font-mono text-[11.5px] text-ink-2">
    {tool.isRunning ? (
      <CircleNotchIcon
        aria-hidden="true"
        className="size-3 animate-spin text-live motion-reduce:animate-none"
      />
    ) : (
      <WrenchIcon aria-hidden="true" className="size-3 text-muted-foreground" />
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
  <span className="inline-flex h-6 items-center gap-1.5 rounded-sm border border-line bg-sunken px-2 text-[11.5px] text-ink-2">
    <SparkleIcon aria-hidden="true" className="size-3 text-muted-foreground" />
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
    <div className={cn("flex flex-col gap-4", className)}>
      {turns.map((turn) => {
        const isActive = turn.id === activeTurnId;
        const handoverOnly =
          turn.handover !== undefined &&
          !turn.text &&
          !turn.toolCalls?.length &&
          !turn.skillCalls?.length;
        return (
          <div
            key={turn.id}
            aria-current={isActive ? "true" : undefined}
            className={cn(
              "flex flex-col gap-1.5 transition-colors",
              isActive && "-mx-2 rounded-md bg-sunken px-2 py-1.5",
            )}
          >
            {turn.handover ? <VoiceHandoverDivider handover={turn.handover} /> : null}
            {handoverOnly ? null : (
              <>
                <div className="flex items-baseline gap-2">
                  <span
                    className={cn(
                      "text-label uppercase",
                      turn.speaker === "agent" ? "text-primary-text" : "text-muted-foreground",
                    )}
                  >
                    {turn.speaker === "agent" ? turn.agent?.name || agentName : callerName}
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
                      size === "lg" ? "text-[17px]/7 sm:text-[19px]/8" : "text-body",
                      turn.isInterim ? "italic text-muted-foreground" : "text-ink",
                    )}
                  >
                    {turn.text}
                  </p>
                ) : null}

                {showLatency && turn.latency ? <VoiceLatencyStrip latency={turn.latency} /> : null}
              </>
            )}
          </div>
        );
      })}
      <div ref={endRef} />
    </div>
  );
});
