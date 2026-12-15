import { cn } from "@avplatform/ui/lib";
import { Tooltip } from "@avplatform/ui/tooltip";
import {
  type VoiceTurnStage,
  type VoiceTurnStageKey,
  getPipelineTurnStages,
  isRealtimeVoiceTurn,
} from "@avplatform/voice-client";

import type { VoiceTurnLatency } from "../../types/voice-call.type";

const PIPELINE_TARGET_MS = 1100;
const REALTIME_TARGET_MS = 950;
const END_TO_END_SLOW_MS = 1500;

const claimTone = (ms: number, targetMs: number) =>
  ms <= targetMs
    ? "bg-ok/10 text-ok ring-ok/25"
    : ms <= END_TO_END_SLOW_MS
      ? "bg-warn/10 text-warn ring-warn/30"
      : "bg-bad/10 text-bad ring-bad/25";

const duration = (ms: number) =>
  ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;

/** Stage hues from the builder: waiting for and transcribing the caller is sky, the model primary, speech magenta. */
const STAGE_TONES: Record<VoiceTurnStageKey, string> = {
  silence: "bg-[color-mix(in_srgb,var(--ai-sky)_40%,var(--surface))]",
  endpointing: "bg-[color-mix(in_srgb,var(--ai-sky)_70%,var(--surface))]",
  stt: "bg-[var(--ai-sky)]",
  firstToken: "bg-primary",
  firstAudio: "bg-[var(--ai-magenta-text)]",
};

type LatencyRow = {
  label: string;
  value: number | null;
  description: string;
  stage?: VoiceTurnStageKey;
};

const STAGE_COPY: Record<VoiceTurnStageKey, { label: string; description: string }> = {
  silence: {
    label: "Silence wait",
    description:
      "From the caller going quiet until the final speech-to-text call began: the silence and end-of-turn wait.",
  },
  endpointing: {
    label: "Endpointing",
    description:
      "From the caller going quiet to the final transcript, including the speech-to-text service's finishing time.",
  },
  stt: {
    label: "STT",
    description: "Time the speech-to-text service took for the caller's final transcript.",
  },
  firstToken: {
    label: "First token",
    description: "From the final transcript to the language model's first token.",
  },
  firstAudio: {
    label: "TTS",
    description: "From the language model's first token to the first synthesized audio.",
  },
};

const getStageRows = (stages: VoiceTurnStage[]): LatencyRow[] =>
  stages.map(({ key, ms }) => ({
    label: STAGE_COPY[key].label,
    value: ms,
    description: `${STAGE_COPY[key].description} The stages add up to Caller → speaking.`,
    stage: key,
  }));

const getPipelineStages = (latency: VoiceTurnLatency) =>
  isRealtimeVoiceTurn(latency) ? null : getPipelineTurnStages(latency);

const getBreakdownRows = (latency: VoiceTurnLatency): LatencyRow[] => {
  const stages = getPipelineStages(latency);
  if (stages) return getStageRows(stages);

  return [
    {
      label: "STT",
      value: latency.speechToTextMs,
      description: "Time the speech-to-text service took for the caller's final transcript.",
    },
    {
      label: "Endpointing",
      value: latency.endpointingMs,
      description:
        "From the caller going quiet to the final transcript. Includes the speech-to-text time.",
    },
    {
      label: "First token",
      value: latency.firstTokenMs,
      description: "From the final transcript to the language model's first token.",
    },
    {
      label: "TTFT",
      value: latency.ttftMs,
      description: "Time the realtime model took to produce its first token.",
    },
    {
      label: "First audio",
      value: latency.firstAudioMs,
      description: isRealtimeVoiceTurn(latency)
        ? "From the caller going quiet to the realtime model's first audio."
        : "From the final transcript to the first synthesized audio. Includes the first token.",
    },
    {
      label: "Response",
      value: latency.durationMs,
      description: "Length of the realtime model's full reply.",
    },
  ];
};

const getRows = (latency: VoiceTurnLatency, targetMs: number, heardMs: number | null) =>
  [
    ...getBreakdownRows(latency),
    {
      label: "Caller → speaking",
      value: latency.callerToSpeakingMs,
      description: `Measured on the server: the caller going quiet to the agent's first audio frame handed to the call, before network delivery and the browser's buffering. Target ${targetMs} ms.`,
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
 * Per-turn timing by stage; a pipeline turn's stages add up to caller-to-speaking. Only
 * caller-to-first-audio is scored, against 950 ms realtime / 1100 ms pipeline: the browser
 * figure when known, else the server's.
 */
export const VoiceLatencyStrip = ({
  latency,
  heardMs = null,
  className,
}: VoiceLatencyStripProps) => {
  const targetMs = isRealtimeVoiceTurn(latency) ? REALTIME_TARGET_MS : PIPELINE_TARGET_MS;
  const scoredLabel = heardMs === null ? "Caller → speaking" : "Heard";
  const rows = getRows(latency, targetMs, heardMs).filter(
    (row): row is LatencyRow & { value: number } => row.value !== null,
  );

  if (!rows.length) return null;

  return (
    <dl
      className={cn(
        "flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px]/4 text-muted-foreground",
        className,
      )}
    >
      {rows.map((row) => {
        const isScored = row.label === scoredLabel;
        return (
          <Tooltip key={row.label} content={row.description}>
            <div
              className={cn(
                "flex cursor-help items-center gap-1",
                isScored && [
                  "rounded-full px-2 py-px ring-1 ring-inset",
                  claimTone(row.value, targetMs),
                ],
              )}
            >
              <dt className="flex items-center gap-1.5">
                {row.stage && (
                  <span
                    aria-hidden="true"
                    className={cn("size-1.5 shrink-0 rounded-full", STAGE_TONES[row.stage])}
                  />
                )}
                {row.label}
              </dt>
              <dd className={isScored ? "font-medium" : "text-ink-2"}>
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

/**
 * A pipeline turn's stages as one bar, each segment as wide as its share of caller-to-speaking.
 * Decorative: the latency strip lists the same figures as text. Renders nothing for realtime turns.
 */
export const VoiceStageBar = ({
  latency,
  className,
}: {
  latency: VoiceTurnLatency;
  className?: string;
}) => {
  const stages = getPipelineStages(latency)?.filter((stage) => stage.ms > 0);
  if (!stages?.length) return null;

  return (
    <div aria-hidden="true" className={cn("flex h-2 min-w-0 gap-0.5", className)}>
      {stages.map((stage) => (
        <Tooltip key={stage.key} content={`${STAGE_COPY[stage.key].label} ${duration(stage.ms)}`}>
          <span
            className={cn(
              "h-full min-w-1 basis-0 rounded-full transition-[flex-grow] duration-500 motion-reduce:transition-none",
              STAGE_TONES[stage.key],
            )}
            style={{ flexGrow: stage.ms }}
          />
        </Tooltip>
      ))}
    </div>
  );
};
