import { Skeleton } from "@avplatform/ui";
import { useEffect, useRef, useState } from "react";

import { SLIDE_PREVIEW_UNAVAILABLE_MESSAGE } from "../constants/chat-file.constant";
import { useSlideCount } from "../hooks/useSlideCount.hook";
import { useSlidePicture } from "../hooks/useSlidePicture.hook";
import { type ChatSlideSource } from "./ChatFilePreview";

const DEFAULT_ASPECT_RATIO = 16 / 9;
const PRELOAD_MARGIN = "800px 0px";

type SlidePictureProps = {
  source: ChatSlideSource;
  number: number;
  scroller: HTMLElement;
  aspectRatio: number;
  onAspectRatio: (aspectRatio: number) => void;
};

const SlidePicture = ({
  source,
  number,
  scroller,
  aspectRatio,
  onAspectRatio,
}: SlidePictureProps) => {
  const slotRef = useRef<HTMLDivElement>(null);
  const [isNear, setIsNear] = useState(false);
  const picture = useSlidePicture(source, number, isNear);

  useEffect(() => {
    const slot = slotRef.current;
    if (!slot) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        setIsNear(true);
        observer.disconnect();
      },
      { root: scroller, rootMargin: PRELOAD_MARGIN },
    );
    observer.observe(slot);
    return () => observer.disconnect();
  }, [scroller]);

  return (
    <section aria-label={`Slide ${number}`} className="mx-auto w-full max-w-4xl">
      <h3 className="mb-1.5 text-xs font-medium text-muted-foreground">Slide {number}</h3>
      <div
        ref={slotRef}
        style={{ aspectRatio }}
        className="overflow-hidden rounded-lg border border-line bg-white"
      >
        {picture === "failed" ? (
          <p className="flex size-full items-center justify-center text-sm text-muted-foreground">
            This slide isn't available right now.
          </p>
        ) : picture ? (
          <img
            src={picture}
            alt={`Slide ${number}`}
            className="block size-full"
            onLoad={(event) => {
              const { naturalWidth, naturalHeight } = event.currentTarget;
              if (naturalWidth > 0 && naturalHeight > 0)
                onAspectRatio(naturalWidth / naturalHeight);
            }}
          />
        ) : (
          <Skeleton className="size-full rounded-none" />
        )}
      </div>
    </section>
  );
};

const isTyping = () =>
  document.activeElement instanceof HTMLElement &&
  document.activeElement.matches("input, textarea, select, [contenteditable='true']");

/** A read-only PowerPoint preview: every slide as a picture, one under the other, loaded as it scrolls into view. */
export const ChatSlideViewer = ({ source }: { source: ChatSlideSource }) => {
  const state = useSlideCount(source);
  const [scroller, setScroller] = useState<HTMLDivElement | null>(null);
  const [aspectRatio, setAspectRatio] = useState(DEFAULT_ASPECT_RATIO);

  useEffect(() => {
    if (!isTyping()) scroller?.focus({ preventScroll: true });
  }, [scroller]);

  return (
    <div
      ref={setScroller}
      role="region"
      tabIndex={0}
      aria-label="Slides"
      className="h-full space-y-6 overflow-y-auto bg-sunken p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:p-6"
    >
      {state.status === "error" && (
        <p className="text-sm text-muted-foreground">{SLIDE_PREVIEW_UNAVAILABLE_MESSAGE}</p>
      )}
      {state.status === "loading" && (
        <div role="status" aria-label="Preparing slides">
          <Skeleton className="mx-auto aspect-video w-full max-w-4xl rounded-lg" />
        </div>
      )}
      {state.status === "ready" &&
        scroller &&
        Array.from({ length: state.count }, (_, index) => (
          <SlidePicture
            key={index}
            source={source}
            number={index + 1}
            scroller={scroller}
            aspectRatio={aspectRatio}
            onAspectRatio={setAspectRatio}
          />
        ))}
    </div>
  );
};
