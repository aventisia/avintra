import { IconTile } from "@avplatform/ui/icon-tile";
import { cn } from "@avplatform/ui/lib";
import { BrainIcon, EarIcon, SpeakerHighIcon } from "@phosphor-icons/react";

import type { VoiceCallState } from "../../types/voice-call.type";

const PHASES = [
  {
    state: "listening",
    label: "Hears",
    Icon: EarIcon,
    tone: "sky",
    pill: "bg-[color-mix(in_srgb,var(--ai-sky)_9%,var(--surface))] ring-[color-mix(in_srgb,var(--ai-sky)_24%,transparent)]",
  },
  {
    state: "thinking",
    label: "Thinks",
    Icon: BrainIcon,
    tone: "primary",
    pill: "bg-[color-mix(in_srgb,var(--primary)_9%,var(--surface))] ring-[color-mix(in_srgb,var(--primary)_24%,transparent)]",
  },
  {
    state: "speaking",
    label: "Speaks",
    Icon: SpeakerHighIcon,
    tone: "magenta",
    pill: "bg-[color-mix(in_srgb,var(--ai-magenta-text)_9%,var(--surface))] ring-[color-mix(in_srgb,var(--ai-magenta-text)_24%,transparent)]",
  },
] as const;

/** Hears, thinks, and speaks, in the builder's stage icons and hues, with the call's stage lit. */
export const VoicePhaseTrack = ({
  state,
  isMuted,
}: {
  state: VoiceCallState;
  isMuted: boolean;
}) => (
  <div aria-hidden="true" className="flex items-center">
    {PHASES.map((phase, index) => {
      const isCurrent = phase.state === state && !(isMuted && state === "listening");
      return (
        <span key={phase.state} className="flex items-center">
          {index > 0 && <span className="mx-1 h-px w-3 bg-line-strong/40" />}
          <span
            className={cn(
              "flex items-center gap-1.5 rounded-full py-0.5 pl-0.5 pr-2.5 ring-1 ring-inset transition-[background-color,box-shadow,opacity] duration-300 motion-reduce:transition-none",
              isCurrent ? phase.pill : "opacity-60 ring-transparent",
            )}
          >
            <IconTile
              Icon={phase.Icon}
              size="xs"
              tone={isCurrent ? phase.tone : "neutral"}
              className="rounded-full"
            />
            <span
              className={cn(
                "font-mono text-label uppercase",
                isCurrent ? "text-ink" : "text-muted-foreground",
              )}
            >
              {phase.label}
            </span>
          </span>
        </span>
      );
    })}
  </div>
);
