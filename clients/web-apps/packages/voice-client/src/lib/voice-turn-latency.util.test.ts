import { describe, expect, it } from "vitest";

import { advanceTurnLatency } from "./voice-turn-latency.util";

const idle = { speaking: false, lastVoiceAt: 0, turnStartedAt: null };

describe("advanceTurnLatency", () => {
  it("measures from the last voiced caller sample to the first agent frame", () => {
    let step = advanceTurnLatency(idle, {
      at: 100,
      micVoice: true,
      agentVoice: false,
      silenceMs: 250,
    });
    expect(step.state.speaking).toBe(true);

    step = advanceTurnLatency(step.state, {
      at: 200,
      micVoice: false,
      agentVoice: false,
      silenceMs: 250,
    });
    expect(step.state.turnStartedAt).toBeNull();

    step = advanceTurnLatency(step.state, {
      at: 450,
      micVoice: false,
      agentVoice: false,
      silenceMs: 250,
    });
    expect(step.state.turnStartedAt).toBe(100);

    step = advanceTurnLatency(step.state, {
      at: 700,
      micVoice: false,
      agentVoice: true,
      silenceMs: 250,
    });
    expect(step.t0ToT9Ms).toBe(600);
  });

  it("ignores agent audio until the caller has been silent for the gap", () => {
    let step = advanceTurnLatency(
      { speaking: true, lastVoiceAt: 100, turnStartedAt: null },
      { at: 200, micVoice: false, agentVoice: true, silenceMs: 250 },
    );
    expect(step.t0ToT9Ms).toBeNull();

    step = advanceTurnLatency(step.state, {
      at: 400,
      micVoice: false,
      agentVoice: true,
      silenceMs: 250,
    });
    expect(step.t0ToT9Ms).toBe(300);
  });

  it("reports one sample per caller turn", () => {
    const step = advanceTurnLatency(
      { speaking: false, lastVoiceAt: 0, turnStartedAt: 100 },
      { at: 700, micVoice: false, agentVoice: true, silenceMs: 250 },
    );

    const again = advanceTurnLatency(step.state, {
      at: 720,
      micVoice: false,
      agentVoice: true,
      silenceMs: 250,
    });
    expect(again.t0ToT9Ms).toBeNull();
  });

  it("drops a pending measurement when the caller speaks again", () => {
    const step = advanceTurnLatency(
      { speaking: false, lastVoiceAt: 0, turnStartedAt: 100 },
      { at: 700, micVoice: true, agentVoice: false, silenceMs: 250 },
    );

    expect(step.state.turnStartedAt).toBeNull();
    expect(step.t0ToT9Ms).toBeNull();
  });
});
