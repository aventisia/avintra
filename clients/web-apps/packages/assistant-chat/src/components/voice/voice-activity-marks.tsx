import { cn } from "@avplatform/ui/lib";
import { BrainIcon } from "@phosphor-icons/react";

/** A four-point star with concave sides, centred on (x, y). */
const toStarPath = (x: number, y: number, radius: number) => {
  const near = radius * 0.06;
  const far = radius * 0.46;
  return [
    `M${x} ${y - radius}`,
    `C${x + near} ${y - far} ${x + far} ${y - near} ${x + radius} ${y}`,
    `C${x + far} ${y + near} ${x + near} ${y + far} ${x} ${y + radius}`,
    `C${x - near} ${y + far} ${x - far} ${y + near} ${x - radius} ${y}`,
    `C${x - far} ${y - near} ${x - near} ${y - far} ${x} ${y - radius}Z`,
  ].join("");
};

const SYNAPSE_SPARKS = [
  toStarPath(27.5, 4.5, 3.5),
  toStarPath(3.5, 6, 2.25),
  toStarPath(29.5, 22.5, 2.25),
];

const SYNAPSE_DELAYS = ["[animation-delay:0s]", "[animation-delay:1.2s]", "[animation-delay:2.4s]"];

const DOT_DELAYS = ["[animation-delay:0s]", "[animation-delay:0.15s]", "[animation-delay:0.3s]"];

/** Three rising dots for words that are still being transcribed. */
export const VoiceDots = ({
  className,
  dotClassName,
}: {
  className?: string;
  dotClassName?: string;
}) => (
  <span aria-hidden="true" className={cn("inline-flex items-center gap-1", className)}>
    {DOT_DELAYS.map((delay) => (
      <span
        key={delay}
        className={cn(
          "size-1.5 rounded-full bg-current animate-voice-dot motion-reduce:animate-none",
          delay,
          dotClassName,
        )}
      />
    ))}
  </span>
);

/**
 * A brain in the current colour for a model that is reasoning: it pulses while sparks fire
 * around it in turn; still under reduced motion.
 */
export const VoiceBrain = ({ className }: { className?: string }) => (
  <svg aria-hidden="true" viewBox="0 0 32 32" className={cn("size-12 overflow-visible", className)}>
    <g className="origin-center animate-voice-think-pulse [transform-box:fill-box] motion-reduce:animate-none">
      <BrainIcon weight="duotone" x={5} y={5} size={22} />
    </g>
    {SYNAPSE_SPARKS.map((path, index) => (
      <path
        key={path}
        d={path}
        fill="currentColor"
        className={cn(
          "origin-center animate-voice-twinkle [transform-box:fill-box] motion-reduce:animate-none",
          SYNAPSE_DELAYS[index],
        )}
      />
    ))}
  </svg>
);
