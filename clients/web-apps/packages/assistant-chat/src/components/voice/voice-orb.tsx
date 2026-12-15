import { cn } from "@avplatform/ui/lib";
import {
  HeadsetIcon,
  MicrophoneSlashIcon,
  PhoneDisconnectIcon,
  PhoneOutgoingIcon,
  WarningIcon,
  WaveformIcon,
} from "@phosphor-icons/react";
import { useCallback, useRef } from "react";

import { VOICE_CALL_STATE_LABELS } from "../../lib/voice-call-labels";
import type { VoiceCallController, VoiceCallState } from "../../types/voice-call.type";
import { VoiceBrain } from "./voice-activity-marks";
import { VoiceWaveform } from "./voice-waveform";

type OrbLook = VoiceCallState | "muted";

/** Hue of each look, matching the builder's stages: sky hears, primary thinks, magenta speaks. */
const ORB_TONES: Record<OrbLook, string> = {
  idle: "[--orb:var(--primary)]",
  connecting: "[--orb:var(--primary)]",
  listening: "[--orb:var(--ai-sky)]",
  muted: "[--orb:var(--line-strong)]",
  thinking: "[--orb:var(--primary)]",
  speaking: "[--orb:var(--ai-magenta-text)]",
  transferred: "[--orb:var(--ai-sky)]",
  ended: "[--orb:var(--line-strong)]",
  error: "[--orb:var(--bad)]",
};

const AURA_STYLES: Record<OrbLook, string> = {
  idle: "opacity-50",
  connecting: "opacity-70",
  listening: "opacity-100",
  muted: "opacity-0",
  thinking: "opacity-90 animate-voice-glow motion-reduce:animate-none",
  speaking: "opacity-100",
  transferred: "opacity-100",
  ended: "opacity-0",
  error: "opacity-60",
};

const ORB_ICONS = {
  idle: WaveformIcon,
  connecting: PhoneOutgoingIcon,
  muted: MicrophoneSlashIcon,
  transferred: HeadsetIcon,
  ended: PhoneDisconnectIcon,
  error: WarningIcon,
} as const;

type OrbMarkProps = {
  look: OrbLook;
  isLarge: boolean;
  readAudioBands?: VoiceCallController["readAudioBands"];
  onLevel: (level: number) => void;
};

const OrbMark = ({ look, isLarge, readAudioBands, onLevel }: OrbMarkProps) => {
  if (look === "listening" || look === "speaking") {
    const source = look === "speaking" ? "agent" : "caller";
    return (
      <VoiceWaveform
        key={look}
        readBands={readAudioBands && ((bandCount) => readAudioBands(source, bandCount))}
        fallback={look === "speaking" ? "sway" : "rest"}
        barCount={isLarge ? 11 : 9}
        onLevel={onLevel}
        className={
          isLarge ? "h-[clamp(2.5rem,8.6svh,5rem)] gap-[clamp(0.12rem,0.41svh,0.24rem)]" : undefined
        }
        barClassName={isLarge ? "w-[clamp(0.21rem,0.72svh,0.42rem)] min-h-1.5" : undefined}
      />
    );
  }
  if (look === "thinking")
    return <VoiceBrain className={isLarge ? "size-[clamp(2.5rem,8.6svh,5rem)]" : undefined} />;

  const Icon = ORB_ICONS[look];
  return (
    <Icon
      aria-hidden="true"
      weight="duotone"
      className={isLarge ? "size-[clamp(2.5rem,8.6svh,5rem)]" : "size-9"}
    />
  );
};

export type VoiceOrbProps = {
  state: VoiceCallState;
  isMuted?: boolean;
  size?: "md" | "lg";
  /** Drives the waveform from the live voice; without it the waveform rests or sways. */
  readAudioBands?: VoiceCallController["readAudioBands"];
  className?: string;
};

/**
 * Call-state orb in the builder's stage hues: listening is sky, thinking primary, speaking
 * magenta, errors `bad`; a muted microphone and an ended call fall back to neutral. While
 * someone talks, its waveform, halo and glow follow their voice.
 */
export const VoiceOrb = ({
  state,
  isMuted,
  size = "md",
  readAudioBands,
  className,
}: VoiceOrbProps) => {
  const look: OrbLook = isMuted && state === "listening" ? "muted" : state;
  const isLarge = size === "lg";
  const rootRef = useRef<HTMLDivElement>(null);
  const setVoiceLevel = useCallback((level: number) => {
    rootRef.current?.style.setProperty("--voice-level", level.toFixed(3));
  }, []);

  return (
    <div
      ref={rootRef}
      role="img"
      aria-label={isMuted ? "Microphone muted" : VOICE_CALL_STATE_LABELS[state]}
      className={cn(
        "relative grid shrink-0 place-items-center",
        isLarge ? "size-[clamp(7rem,24svh,14rem)]" : "size-28",
        ORB_TONES[look],
        className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "absolute -inset-[8%] rounded-full bg-[color-mix(in_srgb,var(--orb)_24%,transparent)] blur-2xl transition-[background-color,opacity] duration-500 [transform:scale(calc(0.9+var(--voice-level,0)*0.3))] motion-reduce:transition-none",
          AURA_STYLES[look],
        )}
      />

      {(look === "thinking" || look === "speaking") &&
        ["", "[animation-delay:1.2s]"].map((delay) => (
          <span
            key={delay}
            aria-hidden="true"
            className={cn(
              "absolute inset-[13%] rounded-full border-2 border-[color-mix(in_srgb,var(--orb)_45%,transparent)] animate-voice-ripple motion-reduce:hidden",
              delay,
            )}
          />
        ))}

      <span
        aria-hidden="true"
        className={cn(
          "absolute inset-0 rounded-full border border-[color-mix(in_srgb,var(--orb)_30%,transparent)] transition-colors duration-500 [transform:scale(calc(1+var(--voice-level,0)*0.08))] motion-reduce:transition-none",
        )}
      />

      {look === "connecting" && (
        <span
          aria-hidden="true"
          className="absolute inset-0 animate-spin rounded-full bg-[conic-gradient(from_0deg,transparent_45%,var(--orb))] [animation-duration:2.4s] [mask:radial-gradient(farthest-side,transparent_calc(100%-2px),#000_calc(100%-1.5px))] motion-reduce:animate-none"
        />
      )}

      <span
        aria-hidden="true"
        className="absolute inset-[13%] overflow-hidden rounded-full bg-[color-mix(in_srgb,var(--orb)_16%,var(--surface))] shadow-[0_10px_28px_-10px_color-mix(in_srgb,var(--orb)_65%,transparent)] ring-1 ring-inset ring-[color-mix(in_srgb,var(--orb)_32%,transparent)] transition-[background-color,box-shadow] duration-500 motion-reduce:transition-none"
      >
        <span className="absolute inset-0 bg-[radial-gradient(circle_at_32%_24%,rgb(255_255_255/0.75),transparent_58%)] dark:bg-[radial-gradient(circle_at_32%_24%,rgb(255_255_255/0.1),transparent_58%)]" />
      </span>

      <span className="relative grid place-items-center text-[color-mix(in_srgb,var(--orb)_82%,var(--ink))] transition-colors duration-500 motion-reduce:transition-none">
        <OrbMark
          look={look}
          isLarge={isLarge}
          readAudioBands={readAudioBands}
          onLevel={setVoiceLevel}
        />
      </span>
    </div>
  );
};
