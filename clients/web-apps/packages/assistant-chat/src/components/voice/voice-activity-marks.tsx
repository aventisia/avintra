import { cn } from "@avplatform/ui/lib";

const BAR_SHAPES = [
  "h-[45%] [animation-delay:-0.3s] [animation-duration:0.9s]",
  "h-[80%] [animation-delay:-0.8s] [animation-duration:1.1s]",
  "h-full [animation-delay:-0.5s] [animation-duration:0.8s]",
  "h-[70%] [animation-delay:-0.1s] [animation-duration:1s]",
  "h-1/2 [animation-delay:-0.6s] [animation-duration:0.85s]",
];

const DOT_DELAYS = ["[animation-delay:0s]", "[animation-delay:0.15s]", "[animation-delay:0.3s]"];

/** Equalizer bars for a voice that is speaking; a still waveform under reduced motion. */
export const VoiceBars = ({
  className,
  barClassName,
}: {
  className?: string;
  barClassName?: string;
}) => (
  <span aria-hidden="true" className={cn("flex h-8 items-center gap-[3px]", className)}>
    {BAR_SHAPES.map((shape) => (
      <span
        key={shape}
        className={cn(
          "w-[3px] rounded-full bg-current animate-voice-bar motion-reduce:animate-none",
          shape,
          barClassName,
        )}
      />
    ))}
  </span>
);

/** Three rising dots for work in progress, such as thinking or words still being transcribed. */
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
