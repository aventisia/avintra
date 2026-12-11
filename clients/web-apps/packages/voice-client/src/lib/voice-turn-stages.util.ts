import type { VoiceTurnLatency } from "../types/voice-session.type";

export type VoiceTurnStageKey = "silence" | "endpointing" | "stt" | "firstToken" | "firstAudio";

export type VoiceTurnStage = { key: VoiceTurnStageKey; ms: number };

/** A turn with neither a speech-to-text call nor a language-model token ran on the realtime engine. */
export const isRealtimeVoiceTurn = (latency: VoiceTurnLatency): boolean =>
  latency.speechToTextMs === null && latency.firstTokenMs === null;

/**
 * Splits a pipeline turn into consecutive stages that add up to the caller-to-speaking time:
 * the wait for the final transcript (split into silence and speech-to-text when a separate
 * speech-to-text call was timed), the language model's first token, and the speech synthesis.
 * Returns null when a stage cannot be derived.
 */
export const getPipelineTurnStages = (latency: VoiceTurnLatency): VoiceTurnStage[] | null => {
  const { endpointingMs, firstTokenMs, firstAudioMs, speechToTextMs } = latency;
  if (endpointingMs === null || firstTokenMs === null || firstAudioMs === null) return null;
  if (firstAudioMs < firstTokenMs) return null;

  const transcriptStages: VoiceTurnStage[] =
    speechToTextMs !== null && speechToTextMs <= endpointingMs
      ? [
          { key: "silence", ms: endpointingMs - speechToTextMs },
          { key: "stt", ms: speechToTextMs },
        ]
      : [{ key: "endpointing", ms: endpointingMs }];

  return [
    ...transcriptStages,
    { key: "firstToken", ms: firstTokenMs },
    { key: "firstAudio", ms: firstAudioMs - firstTokenMs },
  ];
};
