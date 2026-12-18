import { cn } from "@avplatform/ui/lib";
import { ArrowLeftIcon, ArrowRightIcon } from "@phosphor-icons/react";
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";

import { SLIDE_DESIGN_BLOCKED_MESSAGE } from "../constants/chat-file.constant";
import { DEFAULT_ZOOM_INDEX, ZOOM_LEVELS } from "../constants/zoom.constant";
import { useIsFrameBlocked } from "../hooks/useIsFrameBlocked.hook";
import { isTyping } from "../utils/is-typing.util";
import { SLIDE_HEIGHT, SLIDE_WIDTH, parseSlideDeck } from "../utils/slide-deck.util";
import { ChatHtmlPreviewFrame } from "./ChatHtmlPreviewFrame";
import { ChatIconButton } from "./ChatIconButton";
import { ChatSlideThumbnail } from "./ChatSlideThumbnail";
import { ChatZoomControls } from "./ChatZoomControls";

const STAGE_PADDING = 32;

const stepFor = (key: string, current: number, last: number) => {
  if (key === "ArrowRight" || key === "ArrowDown" || key === "PageDown") return current + 1;
  if (key === "ArrowLeft" || key === "ArrowUp" || key === "PageUp") return current - 1;
  if (key === "Home") return 0;
  if (key === "End") return last;
  return null;
};

const useFitScale = (stage: HTMLElement | null) => {
  const [fit, setFit] = useState(0.5);
  useEffect(() => {
    if (!stage || typeof ResizeObserver === "undefined") return;
    const measure = () =>
      setFit(
        Math.max(
          0.1,
          Math.min(
            (stage.clientWidth - STAGE_PADDING) / SLIDE_WIDTH,
            (stage.clientHeight - STAGE_PADDING) / SLIDE_HEIGHT,
          ),
        ),
      );
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(stage);
    return () => observer.disconnect();
  }, [stage]);
  return fit;
};

type ChatSlideDeckViewerProps = {
  /** The designed deck's page, already checked to hold slides. */
  html: string;
  title: string;
};

/** A read-only viewer for a designed deck (a page with no slides shows as a plain page): one slide at a time in the isolated preview page, with a slide strip, zoom and arrow keys. */
export const ChatSlideDeckViewer = ({ html, title }: ChatSlideDeckViewerProps) => {
  const deck = useMemo(() => parseSlideDeck(html), [html]);
  const [index, setIndex] = useState(0);
  const [zoomIndex, setZoomIndex] = useState(DEFAULT_ZOOM_INDEX);
  const [stage, setStage] = useState<HTMLDivElement | null>(null);
  const regionRef = useRef<HTMLDivElement>(null);
  const currentStripRef = useRef<HTMLButtonElement>(null);
  const isFrameBlocked = useIsFrameBlocked();
  const fit = useFitScale(stage);

  useEffect(() => {
    if (!isTyping()) regionRef.current?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    currentStripRef.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [index]);

  const page = useMemo(() => deck?.pageFor(index) ?? "", [deck, index]);
  if (!deck) return <ChatHtmlPreviewFrame html={html} title={title} />;

  const last = deck.count - 1;
  const current = Math.min(index, last);
  const goTo = (next: number) => setIndex(Math.min(Math.max(next, 0), last));
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const next = stepFor(event.key, current, last);
    if (next === null) return;
    event.preventDefault();
    goTo(next);
  };
  const scale = fit * ZOOM_LEVELS[zoomIndex]!;

  return (
    <div
      ref={regionRef}
      role="region"
      tabIndex={0}
      aria-label="Slides"
      onKeyDown={onKeyDown}
      className="flex h-full flex-col bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
    >
      <div ref={setStage} className="min-h-0 flex-1 overflow-auto p-4">
        {isFrameBlocked ? (
          <div className="mx-auto max-w-3xl space-y-2 rounded-lg border border-line bg-surface p-6 text-sm text-ink">
            <p className="text-muted-foreground">{SLIDE_DESIGN_BLOCKED_MESSAGE}</p>
            {deck.texts[current]!.map((line, i) => (
              <p key={i}>{line}</p>
            ))}
          </div>
        ) : (
          <div
            className="mx-auto"
            style={{ width: SLIDE_WIDTH * scale, height: SLIDE_HEIGHT * scale }}
          >
            <div
              className="pointer-events-none origin-top-left overflow-hidden rounded-lg border border-line bg-white"
              style={{ width: SLIDE_WIDTH, height: SLIDE_HEIGHT, transform: `scale(${scale})` }}
            >
              <ChatHtmlPreviewFrame html={page} title={`${title}, slide ${current + 1}`} />
            </div>
          </div>
        )}
      </div>
      <div className="flex shrink-0 items-center justify-center gap-1 border-t border-line bg-surface px-2 py-1.5 dark:bg-bg">
        <ChatIconButton
          label="Previous slide"
          disabled={current === 0}
          onClick={() => goTo(current - 1)}
        >
          <ArrowLeftIcon />
        </ChatIconButton>
        <span
          role="status"
          className="min-w-16 text-center text-xs tabular-nums text-muted-foreground"
        >
          {current + 1} of {deck.count}
        </span>
        <ChatIconButton
          label="Next slide"
          disabled={current === last}
          onClick={() => goTo(current + 1)}
        >
          <ArrowRightIcon />
        </ChatIconButton>
        {!isFrameBlocked && (
          <>
            <span className="mx-2 h-4 w-px bg-line" aria-hidden />
            <ChatZoomControls zoomIndex={zoomIndex} onZoomIndexChange={setZoomIndex} />
          </>
        )}
      </div>
      {!isFrameBlocked && (
        <ol
          aria-label="Slide strip"
          className="flex shrink-0 gap-2 overflow-x-auto border-t border-line bg-surface p-2 dark:bg-bg"
        >
          {deck.labels.map((label, i) => (
            <li key={i} className="shrink-0">
              <button
                ref={i === current ? currentStripRef : undefined}
                type="button"
                aria-label={`Go to slide ${i + 1}`}
                aria-current={i === current ? "true" : undefined}
                onClick={() => goTo(i)}
                className={cn(
                  "relative block rounded-md border-2 border-line p-0.5 transition-colors hover:bg-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
                  i === current && "border-focus",
                )}
              >
                <ChatSlideThumbnail page={deck.pageFor(i)} title={label} />
                <span className="absolute bottom-1 left-1 rounded bg-black/60 px-1 text-[10px] tabular-nums text-white">
                  {i + 1}
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
};
