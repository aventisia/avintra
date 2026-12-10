import type { VoiceTurnLatencySample } from "../types/voice-session.type";

const DEFAULT_THRESHOLD = 0.02;
const DEFAULT_SILENCE_MS = 250;
const SAMPLE_INTERVAL_MS = 20;

type TurnLatencyState = {
  speaking: boolean;
  lastVoiceAt: number;
  turnStartedAt: number | null;
};

type TurnLatencyInput = {
  at: number;
  micVoice: boolean;
  agentVoice: boolean;
  silenceMs: number;
};

type Probe = {
  nodes: AudioNode[];
  analyser: AnalyserNode;
  buffer: Float32Array<ArrayBuffer>;
};

const disconnectProbe = (probe: Probe | null): void => {
  probe?.nodes.forEach((node) => node.disconnect());
};

/** One sampling step of the caller-end / agent-start detector. */
export const advanceTurnLatency = (
  state: TurnLatencyState,
  input: TurnLatencyInput,
): { state: TurnLatencyState; t0ToT9Ms: number | null } => {
  let next = state;

  if (input.micVoice) {
    next = { speaking: true, lastVoiceAt: input.at, turnStartedAt: null };
  } else if (state.speaking && input.at - state.lastVoiceAt >= input.silenceMs) {
    next = { ...state, speaking: false, turnStartedAt: state.lastVoiceAt };
  }

  if (next.turnStartedAt === null || !input.agentVoice) return { state: next, t0ToT9Ms: null };
  return {
    state: { ...next, turnStartedAt: null },
    t0ToT9Ms: input.at - next.turnStartedAt,
  };
};

type VoiceTurnLatencyMeterOptions = {
  conversationId: string | null;
  onSample: (sample: VoiceTurnLatencySample) => void;
  threshold?: number;
  silenceMs?: number;
};

/**
 * Measures caller speech end (t0) to first audible agent frame (t9) in the browser.
 */
export class VoiceTurnLatencyMeter {
  private readonly _conversationId: string | null;
  private readonly _onSample: (sample: VoiceTurnLatencySample) => void;
  private readonly _threshold: number;
  private readonly _silenceMs: number;
  private _context: AudioContext | null = null;
  private _mic: Probe | null = null;
  private _agent: Probe | null = null;
  private _micTrack: MediaStreamTrack | null = null;
  private _agentTrack: MediaStreamTrack | null = null;
  private _state: TurnLatencyState = { speaking: false, lastVoiceAt: 0, turnStartedAt: null };
  private _timer: ReturnType<typeof setInterval> | null = null;

  constructor(options: VoiceTurnLatencyMeterOptions) {
    this._conversationId = options.conversationId;
    this._onSample = options.onSample;
    this._threshold = options.threshold ?? DEFAULT_THRESHOLD;
    this._silenceMs = options.silenceMs ?? DEFAULT_SILENCE_MS;
  }

  attachMicrophone(track: MediaStreamTrack): void {
    if (this._micTrack === track) return;
    const previous = this._micTrack;
    if (previous) this.detachMicrophone(previous);
    this._micTrack = track;
    this._mic = this._probe(track);
    this._ensureTimer();
  }

  detachMicrophone(track: MediaStreamTrack): void {
    if (this._micTrack !== track) return;
    this._micTrack = null;
    disconnectProbe(this._mic);
    this._mic = null;
    this._stopTimerIfIdle();
  }

  attachAgent(track: MediaStreamTrack): void {
    if (this._agentTrack === track) return;
    disconnectProbe(this._agent);
    this._agentTrack = track;
    this._agent = this._probe(track);
    this._ensureTimer();
  }

  detachAgent(track: MediaStreamTrack): void {
    if (this._agentTrack !== track) return;
    this._agentTrack = null;
    disconnectProbe(this._agent);
    this._agent = null;
    this._stopTimerIfIdle();
  }

  dispose(): void {
    this._stopTimer();
    this._micTrack = null;
    this._agentTrack = null;
    disconnectProbe(this._mic);
    disconnectProbe(this._agent);
    this._mic = null;
    this._agent = null;
    void this._context?.close();
    this._context = null;
  }

  private _probe(track: MediaStreamTrack): Probe | null {
    try {
      if (typeof AudioContext === "undefined") return null;
      const context = (this._context ??= new AudioContext());
      const source = context.createMediaStreamSource(new MediaStream([track]));
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      // IMPORTANT NOTE: an analyser without a sink is not pulled in some
      // browsers, so route it to the destination through a silent gain.
      const sink = context.createGain();
      sink.gain.value = 0;
      source.connect(analyser);
      analyser.connect(sink);
      sink.connect(context.destination);
      void context.resume();
      return {
        nodes: [source, analyser, sink],
        analyser,
        buffer: new Float32Array(analyser.fftSize),
      };
    } catch {
      return null;
    }
  }

  private _level(probe: Probe): number {
    probe.analyser.getFloatTimeDomainData(probe.buffer);
    let sum = 0;
    for (const sample of probe.buffer) sum += sample * sample;
    return Math.sqrt(sum / probe.buffer.length);
  }

  private _ensureTimer(): void {
    this._timer ??= setInterval(this._sample, SAMPLE_INTERVAL_MS);
  }

  private _stopTimerIfIdle(): void {
    if (this._mic !== null || this._agent !== null) return;
    this._stopTimer();
  }

  private _stopTimer(): void {
    if (this._timer === null) return;
    clearInterval(this._timer);
    this._timer = null;
  }

  private readonly _sample = (): void => {
    const at = Date.now();
    const micVoice = this._mic !== null && this._level(this._mic) >= this._threshold;
    const agentVoice = this._agent !== null && this._level(this._agent) >= this._threshold;
    const result = advanceTurnLatency(this._state, {
      at,
      micVoice,
      agentVoice,
      silenceMs: this._silenceMs,
    });
    this._state = result.state;
    if (result.t0ToT9Ms === null) return;

    this._onSample({
      conversationId: this._conversationId,
      t0ToT9Ms: result.t0ToT9Ms,
      t0At: new Date(at - result.t0ToT9Ms).toISOString(),
      t9At: new Date(at).toISOString(),
    });
  };
}
