import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { VoiceAudioLevels, getBandBins } from "./voice-audio-levels.util";

const SAMPLE_RATE = 48_000;
const FFT_SIZE = 1024;
const HZ_PER_BIN = SAMPLE_RATE / FFT_SIZE;

describe("getBandBins", () => {
  it("splits the voice range into contiguous, widening bands", () => {
    const bands = Array.from({ length: 6 }, (_, band) => getBandBins(band, 6, HZ_PER_BIN));

    expect(bands[0]?.from).toBe(Math.round(90 / HZ_PER_BIN));
    expect(bands.at(-1)?.to).toBe(Math.round(5000 / HZ_PER_BIN));
    bands.forEach(({ from, to }, band) => {
      expect(to).toBeGreaterThan(from);
      if (band > 0) expect(from).toBe(bands[band - 1]?.to);
    });
    expect(bands.at(-1)!.to - bands.at(-1)!.from).toBeGreaterThan(bands[0]!.to - bands[0]!.from);
  });

  it("gives every band at least one bin when bands are narrower than a bin", () => {
    for (let band = 0; band < 40; band++) {
      const { from, to } = getBandBins(band, 40, HZ_PER_BIN);
      expect(to - from).toBeGreaterThanOrEqual(1);
    }
  });
});

describe("VoiceAudioLevels", () => {
  const analysers: { disconnect: ReturnType<typeof vi.fn>; spectrum: number }[] = [];

  beforeEach(() => {
    analysers.length = 0;
    const node = () => ({ connect: vi.fn(), disconnect: vi.fn() });
    vi.stubGlobal(
      "AudioContext",
      class {
        destination = {};
        sampleRate = SAMPLE_RATE;
        createMediaStreamSource = () => node();
        createGain = () => ({ ...node(), gain: { value: 1 } });
        createAnalyser = () => {
          const analyser = {
            ...node(),
            context: this,
            fftSize: 0,
            frequencyBinCount: FFT_SIZE / 2,
            spectrum: 0,
            getByteFrequencyData(bins: Uint8Array) {
              bins.forEach((_, bin) => {
                bins[bin] = (bin * analyser.spectrum) % 256;
              });
            },
          };
          analysers.push(analyser);
          return analyser;
        };
        resume = async () => undefined;
        close = async () => undefined;
      },
    );
    vi.stubGlobal("MediaStream", class {});
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  const liveTrack = () => ({ readyState: "live" }) as MediaStreamTrack;

  it("reads each band's loudest bin, from 0 to 1", () => {
    const levels = new VoiceAudioLevels();
    levels.attach("caller", liveTrack());
    analysers[0]!.spectrum = 1;

    const bands = levels.readBands("caller", 3);

    expect(bands).toEqual([0, 1, 2].map((band) => (getBandBins(band, 3, HZ_PER_BIN).to - 1) / 255));
    levels.dispose();
  });

  it("reads nothing for a source without audio or with an ended track", () => {
    const levels = new VoiceAudioLevels();
    const track = liveTrack();
    levels.attach("agent", track);

    expect(levels.readBands("caller", 3)).toBeNull();
    Object.assign(track, { readyState: "ended" });
    expect(levels.readBands("agent", 3)).toBeNull();
    levels.dispose();
  });

  it("swaps the tap when a source gets a new track and ignores a stale detach", () => {
    const levels = new VoiceAudioLevels();
    const first = liveTrack();
    const second = liveTrack();
    levels.attach("agent", first);
    levels.attach("agent", second);

    expect(analysers[0]?.disconnect).toHaveBeenCalled();

    levels.detach("agent", first);
    expect(levels.readBands("agent", 2)).not.toBeNull();

    levels.detach("agent", second);
    expect(levels.readBands("agent", 2)).toBeNull();
    expect(analysers[1]?.disconnect).toHaveBeenCalled();
  });
});
