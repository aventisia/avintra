import { cn } from "@avplatform/ui/lib";
import { useEffect, useRef } from "react";

const ATTACK = 0.55;
const RELEASE = 0.12;
const NOISE_FLOOR = 0.22;
const EDGE_DAMPING = 0.45;
const SWAY_REST = 0.45;

/** Silence the room's hum and stretch what is left back to the full 0-1 range. */
const toVoiceLevel = (band: number) =>
  Math.min(1, Math.max(0, (band - NOISE_FLOOR) / (1 - NOISE_FLOOR)));

/** A speech-like sway for a voice whose audio cannot be measured. */
const getSwayLevel = (seconds: number, band: number) =>
  SWAY_REST + 0.4 * Math.sin(seconds * 6.3 + band * 1.9) * Math.sin(seconds * 2.1 + band * 0.7 + 1);

const getBarLayout = (barCount: number) => {
  const middle = (barCount - 1) / 2;
  return Array.from({ length: barCount }, (_, bar) => {
    const offset = Math.abs(bar - middle) / middle;
    return { band: Math.abs(bar - middle), reach: 1 - EDGE_DAMPING * offset * offset };
  });
};

export type VoiceWaveformProps = {
  /** Live loudness per band, lowest first; null or missing when there is no audio. */
  readBands?: (bandCount: number) => number[] | null;
  /** Without live audio: `rest` lays the bars flat, `sway` moves them like a voice. */
  fallback: "rest" | "sway";
  /** Odd, so one bar sits in the middle. */
  barCount: number;
  /** Overall loudness from 0 to 1 on every frame, for effects around the waveform. */
  onLevel?: (level: number) => void;
  className?: string;
  barClassName?: string;
};

/**
 * Mirrored live waveform: the middle bars follow the low voice band and the outer bars the
 * higher ones, so both loudness and pitch show, the way dictation tools do.
 */
export const VoiceWaveform = ({
  readBands,
  fallback,
  barCount,
  onLevel,
  className,
  barClassName,
}: VoiceWaveformProps) => {
  const barRefs = useRef<(HTMLSpanElement | null)[]>([]);
  const readBandsRef = useRef(readBands);
  const onLevelRef = useRef(onLevel);
  readBandsRef.current = readBands;
  onLevelRef.current = onLevel;

  useEffect(() => {
    const layout = getBarLayout(barCount);
    const bandCount = (barCount + 1) / 2;
    const levels = new Array<number>(bandCount).fill(0);
    const sways =
      fallback === "sway" && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let frame = 0;

    const draw = (now: number) => {
      const bands = readBandsRef.current?.(bandCount) ?? null;
      let total = 0;
      levels.forEach((level, band) => {
        const target = bands
          ? toVoiceLevel(bands[band] ?? 0)
          : fallback === "rest"
            ? 0
            : sways
              ? getSwayLevel(now / 1000, band)
              : SWAY_REST;
        levels[band] = level + (target - level) * (target > level ? ATTACK : RELEASE);
        total += levels[band];
      });
      layout.forEach(({ band, reach }, bar) => {
        const element = barRefs.current[bar];
        if (element) element.style.height = `${((levels[band] ?? 0) * reach * 100).toFixed(1)}%`;
      });
      onLevelRef.current?.(total / bandCount);
      frame = requestAnimationFrame(draw);
    };

    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      onLevelRef.current?.(0);
    };
  }, [barCount, fallback]);

  return (
    <span aria-hidden="true" className={cn("flex h-12 items-center gap-[3px]", className)}>
      {Array.from({ length: barCount }, (_, bar) => (
        <span
          key={bar}
          ref={(element) => {
            barRefs.current[bar] = element;
          }}
          className={cn("h-0 min-h-1 w-1 rounded-full bg-current", barClassName)}
        />
      ))}
    </span>
  );
};
