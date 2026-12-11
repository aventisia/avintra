import { describe, expect, it } from "vitest";

import type { VoiceTurnLatency } from "../types/voice-session.type";
import { getPipelineTurnStages, isRealtimeVoiceTurn } from "./voice-turn-stages.util";

const latency = (overrides: Partial<VoiceTurnLatency> = {}): VoiceTurnLatency => ({
  speechToTextMs: null,
  endpointingMs: null,
  firstTokenMs: null,
  firstAudioMs: null,
  callerToSpeakingMs: null,
  ttftMs: null,
  durationMs: null,
  ...overrides,
});

const sum = (stages: { ms: number }[] | null) =>
  stages?.reduce((total, stage) => total + stage.ms, 0);

describe("getPipelineTurnStages", () => {
  it("splits a batch turn into silence, speech-to-text, first token and synthesis", () => {
    const stages = getPipelineTurnStages(
      latency({
        speechToTextMs: 1544,
        endpointingMs: 1968,
        firstTokenMs: 2567,
        firstAudioMs: 4397,
        callerToSpeakingMs: 6361,
      }),
    );

    expect(stages).toEqual([
      { key: "silence", ms: 424 },
      { key: "stt", ms: 1544 },
      { key: "firstToken", ms: 2567 },
      { key: "firstAudio", ms: 1830 },
    ]);
    expect(sum(stages)).toBe(6365);
  });

  it("keeps one endpointing stage when speech-to-text streamed and was not timed", () => {
    const stages = getPipelineTurnStages(
      latency({ endpointingMs: 420, firstTokenMs: 610, firstAudioMs: 980 }),
    );

    expect(stages).toEqual([
      { key: "endpointing", ms: 420 },
      { key: "firstToken", ms: 610 },
      { key: "firstAudio", ms: 370 },
    ]);
    expect(sum(stages)).toBe(1400);
  });

  it("falls back to one endpointing stage when speech-to-text exceeds the wait", () => {
    const stages = getPipelineTurnStages(
      latency({ speechToTextMs: 900, endpointingMs: 800, firstTokenMs: 500, firstAudioMs: 900 }),
    );

    expect(stages?.[0]).toEqual({ key: "endpointing", ms: 800 });
  });

  it.each([
    ["endpointing is missing", { firstTokenMs: 500, firstAudioMs: 900 }],
    ["the first token is missing", { endpointingMs: 400, firstAudioMs: 900 }],
    ["the first audio is missing", { endpointingMs: 400, firstTokenMs: 500 }],
    [
      "the first audio precedes the first token",
      { endpointingMs: 400, firstTokenMs: 900, firstAudioMs: 500 },
    ],
  ])("returns null when %s", (_name, overrides) => {
    expect(getPipelineTurnStages(latency(overrides))).toBeNull();
  });
});

describe("isRealtimeVoiceTurn", () => {
  it("treats a streaming speech-to-text pipeline turn as a pipeline turn", () => {
    expect(isRealtimeVoiceTurn(latency({ firstTokenMs: 600, endpointingMs: 400 }))).toBe(false);
  });

  it("treats a batch pipeline turn as a pipeline turn", () => {
    expect(isRealtimeVoiceTurn(latency({ speechToTextMs: 900, firstTokenMs: 600 }))).toBe(false);
  });

  it("treats a turn with neither speech-to-text nor a first token as realtime", () => {
    expect(isRealtimeVoiceTurn(latency({ ttftMs: 700, callerToSpeakingMs: 900 }))).toBe(true);
  });
});
