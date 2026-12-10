import { cn } from "@avplatform/ui/lib";
import { Tooltip } from "@avplatform/ui/tooltip";

import type { VoiceTurnLatency } from "../../types/voice-call.type";

const PIPELINE_TARGET_MS = 1100;
const REALTIME_TARGET_MS = 950;
const END_TO_END_SLOW_MS = 1500;

// IMPORTANT NOTE: only pipeline turns report an STT duration, so a null one
// marks a realtime turn.
const isRealtimeTurn = (latency: VoiceTurnLatency) => latency.speechToTextMs === null;

const claimTone = (ms: number, targetMs: number) =>
  ms <= targetMs ? "text-ok" : ms <= END_TO_END_SLOW_MS ? "text-warn" : "text-bad";

const duration = (ms: number) =>
  ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;

type LatencyRow = {
  label: string;
  value: number | null;
  description: string;
};

const getRows = (latency: VoiceTurnLatency, targetMs: number, heardMs: number | null) =>
  [
    {
      label: "STT",
      value: latency.speechToTextMs,
      description: "Time the speech-to-text service took for the caller's final transcript.",
    },
    {
      label: "Endpointing",
      value: latency.endpointingMs,
      description: "From the caller going quiet to the final transcript.",
    },
    {
      label: "First token",
      value: latency.firstTokenMs,
      description: "From the request to the language model to its first token.",
    },
    {
      label: "TTFT",
      value: latency.ttftMs,
      description: "Time the realtime model took to produce its first token.",
    },
    {
      label: "First audio",
      value: latency.firstAudioMs,
      description: isRealtimeTurn(latency)
        ? "From the caller going quiet to the realtime model's first audio."
        : "From the request to the language model to the first synthesized audio.",
    },
    {
      label: "Response",
      value: latency.durationMs,
      description: "Length of the realtime model's full reply.",
    },
    {
      label: "Caller → speaking",
      value: latency.callerToSpeakingMs,
      description: `Measured on the server: the caller going quiet to the agent's first audio. Target ${targetMs} ms.`,
    },
    {
      label: "Heard",
      value: heardMs,
      description: `Measured in this browser: the caller's voice stopping to the agent's voice arriving. Target ${targetMs} ms.`,
    },
  ] satisfies LatencyRow[];

export type VoiceLatencyStripProps = {
  latency: VoiceTurnLatency;
  /** Browser-measured caller-to-first-audio time; scored against the target when present. */
  heardMs?: number | null;
  className?: string;
};

/**
 * Per-turn timing by stage. Only caller-to-first-audio is scored, against
 * 950 ms realtime / 1100 ms pipeline: the browser figure when known, else the server's.
 */
export const VoiceLatencyStrip = ({
  latency,
  heardMs = null,
  className,
}: VoiceLatencyStripProps) => {
  const targetMs = isRealtimeTurn(latency) ? REALTIME_TARGET_MS : PIPELINE_TARGET_MS;
  const scoredLabel = heardMs === null ? "Caller → speaking" : "Heard";
  const rows = getRows(latency, targetMs, heardMs).filter(
    (row): row is LatencyRow & { value: number } => row.value !== null,
  );

  if (!rows.length) return null;

  return (
    <dl
      className={cn(
        "flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[11px]/4 text-muted-foreground",
        className,
      )}
    >
      {rows.map((row) => {
        const isScored = row.label === scoredLabel;
        return (
          <Tooltip key={row.label} content={row.description}>
            <div className="flex cursor-help gap-1">
              <dt>{row.label}</dt>
              <dd
                className={cn(
                  "text-ink-2",
                  isScored && ["font-medium", claimTone(row.value, targetMs)],
                )}
              >
                {duration(row.value)}
                {isScored && row.value > targetMs ? ` (over ${targetMs} ms target)` : null}
              </dd>
            </div>
          </Tooltip>
        );
      })}
    </dl>
  );
};
