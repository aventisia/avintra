import { cn } from "@avplatform/ui/lib";
import {
  MicrophoneIcon,
  MicrophoneSlashIcon,
  PhoneDisconnectIcon,
  PhoneOutgoingIcon,
  WarningIcon,
  WaveformIcon,
} from "@phosphor-icons/react";

import { VOICE_CALL_STATE_LABELS } from "../../lib/voice-call-labels";
import type { VoiceCallState } from "../../types/voice-call.type";
import { VoiceBars, VoiceDots } from "./voice-activity-marks";

type OrbLook = VoiceCallState | "muted";

/** Hue of each look, matching the builder's stages: sky hears, primary thinks, magenta speaks. */
const ORB_TONES: Record<OrbLook, string> = {
  idle: "[--orb:var(--primary)]",
  connecting: "[--orb:var(--primary)]",
  listening: "[--orb:var(--ai-sky)]",
  muted: "[--orb:var(--line-strong)]",
  thinking: "[--orb:var(--primary)]",
  speaking: "[--orb:var(--ai-magenta-text)]",
  transferred: "[--orb:var(--live)]",
  ended: "[--orb:var(--line-strong)]",
  error: "[--orb:var(--bad)]",
};

const AURA_STYLES: Record<OrbLook, string> = {
  idle: "opacity-50",
  connecting: "opacity-70",
  listening: "opacity-100",
  muted: "opacity-0",
  thinking: "opacity-80",
  speaking: "opacity-100",
  transferred: "opacity-100",
  ended: "opacity-0",
  error: "opacity-60",
};

const ARC_SPEEDS: Partial<Record<OrbLook, string>> = {
  connecting: "[animation-duration:2.4s]",
  thinking: "[animation-duration:1.3s]",
};

const ORB_ICONS = {
  idle: WaveformIcon,
  connecting: PhoneOutgoingIcon,
  listening: MicrophoneIcon,
  muted: MicrophoneSlashIcon,
  transferred: PhoneOutgoingIcon,
  ended: PhoneDisconnectIcon,
  error: WarningIcon,
} as const;

const OrbMark = ({ look, isLarge }: { look: OrbLook; isLarge: boolean }) => {
  if (look === "speaking")
    return (
      <VoiceBars
        className={isLarge ? "h-14 gap-1.5" : undefined}
        barClassName={isLarge ? "w-1.5" : undefined}
      />
    );
  if (look === "thinking")
    return (
      <VoiceDots
        className={isLarge ? "gap-2" : "gap-1.5"}
        dotClassName={isLarge ? "size-3" : "size-2"}
      />
    );

  const Icon = ORB_ICONS[look];
  return (
    <Icon
      aria-hidden="true"
      weight="duotone"
      className={isLarge ? "size-14 sm:size-16" : "size-9"}
    />
  );
};

export type VoiceOrbProps = {
  state: VoiceCallState;
  isMuted?: boolean;
  size?: "md" | "lg";
  className?: string;
};

/**
 * Call-state orb in the builder's stage hues: listening is sky, thinking primary, speaking
 * magenta, errors `bad`; a muted microphone and an ended call fall back to neutral.
 */
export const VoiceOrb = ({ state, isMuted, size = "md", className }: VoiceOrbProps) => {
  const look: OrbLook = isMuted && state === "listening" ? "muted" : state;
  const isLarge = size === "lg";
  const arcSpeed = ARC_SPEEDS[look];

  return (
    <div
      role="img"
      aria-label={isMuted ? "Microphone muted" : VOICE_CALL_STATE_LABELS[state]}
      className={cn(
        "relative grid shrink-0 place-items-center",
        isLarge ? "size-44 sm:size-56" : "size-28",
        ORB_TONES[look],
        className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "absolute -inset-[8%] rounded-full bg-[color-mix(in_srgb,var(--orb)_24%,transparent)] blur-2xl transition-[background-color,opacity] duration-500 motion-reduce:transition-none",
          AURA_STYLES[look],
        )}
      />

      {look === "speaking" &&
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
          "absolute inset-0 rounded-full border border-[color-mix(in_srgb,var(--orb)_30%,transparent)] transition-colors duration-500 motion-reduce:transition-none",
          look === "listening" && "animate-voice-breathe motion-reduce:animate-none",
        )}
      />

      {arcSpeed && (
        <span
          aria-hidden="true"
          className={cn(
            "absolute inset-0 animate-spin rounded-full bg-[conic-gradient(from_0deg,transparent_45%,var(--orb))] [mask:radial-gradient(farthest-side,transparent_calc(100%-2px),#000_calc(100%-1.5px))] motion-reduce:animate-none",
            arcSpeed,
          )}
        />
      )}

      <span
        aria-hidden="true"
        className="absolute inset-[13%] overflow-hidden rounded-full bg-[color-mix(in_srgb,var(--orb)_16%,var(--surface))] shadow-[0_10px_28px_-10px_color-mix(in_srgb,var(--orb)_65%,transparent)] ring-1 ring-inset ring-[color-mix(in_srgb,var(--orb)_32%,transparent)] transition-[background-color,box-shadow] duration-500 motion-reduce:transition-none"
      >
        <span className="absolute inset-0 bg-[radial-gradient(circle_at_32%_24%,rgb(255_255_255/0.75),transparent_58%)] dark:bg-[radial-gradient(circle_at_32%_24%,rgb(255_255_255/0.1),transparent_58%)]" />
      </span>

      <span className="relative grid place-items-center text-[color-mix(in_srgb,var(--orb)_82%,var(--ink))] transition-colors duration-500 motion-reduce:transition-none">
        <OrbMark look={look} isLarge={isLarge} />
      </span>
    </div>
  );
};
