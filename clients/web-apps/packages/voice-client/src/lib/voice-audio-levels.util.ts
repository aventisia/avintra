import type { VoiceAudioSource } from "../types/voice-session.type";
import { type AudioProbe, openAudioProbe } from "./voice-audio-probe.util";

const LOWEST_BAND_HZ = 90;
const HIGHEST_BAND_HZ = 5000;
const ANALYSER_OPTIONS: AnalyserOptions = {
  fftSize: 1024,
  smoothingTimeConstant: 0.55,
  minDecibels: -85,
  maxDecibels: -30,
};

type LevelTap = AudioProbe & { track: MediaStreamTrack; bins: Uint8Array<ArrayBuffer> };

/** Frequency-bin range of one log-spaced band, so each band spans the same musical interval. */
export const getBandBins = (
  band: number,
  bandCount: number,
  hzPerBin: number,
): { from: number; to: number } => {
  const span = HIGHEST_BAND_HZ / LOWEST_BAND_HZ;
  const edgeBin = (edge: number) =>
    Math.round((LOWEST_BAND_HZ * span ** (edge / bandCount)) / hzPerBin);
  const from = edgeBin(band);
  return { from, to: Math.max(from + 1, edgeBin(band + 1)) };
};

/** Live loudness of the caller's microphone and the agent's voice, split into frequency bands. */
export class VoiceAudioLevels {
  private _context: AudioContext | null = null;
  private readonly _taps = new Map<VoiceAudioSource, LevelTap>();

  attach(source: VoiceAudioSource, track: MediaStreamTrack): void {
    if (this._taps.get(source)?.track === track) return;
    this.detach(source);
    const probe = openAudioProbe(
      () => (this._context ??= new AudioContext()),
      track,
      ANALYSER_OPTIONS,
    );
    if (!probe) return;
    this._taps.set(source, {
      ...probe,
      track,
      bins: new Uint8Array(probe.analyser.frequencyBinCount),
    });
  }

  detach(source: VoiceAudioSource, track?: MediaStreamTrack): void {
    const tap = this._taps.get(source);
    if (!tap || (track && tap.track !== track)) return;
    this._taps.delete(source);
    tap.disconnect();
  }

  /** Loudness from 0 to 1 per log-spaced band, lowest first; null while the source has no audio. */
  readBands(source: VoiceAudioSource, bandCount: number): number[] | null {
    const tap = this._taps.get(source);
    if (!tap || tap.track.readyState === "ended") return null;

    tap.analyser.getByteFrequencyData(tap.bins);
    const hzPerBin = tap.analyser.context.sampleRate / tap.analyser.fftSize;
    return Array.from({ length: bandCount }, (_, band) => {
      const { from, to } = getBandBins(band, bandCount, hzPerBin);
      let peak = 0;
      for (let bin = from; bin < to; bin++) peak = Math.max(peak, tap.bins[bin] ?? 0);
      return peak / 255;
    });
  }

  dispose(): void {
    for (const source of [...this._taps.keys()]) this.detach(source);
    void this._context?.close();
    this._context = null;
  }
}
