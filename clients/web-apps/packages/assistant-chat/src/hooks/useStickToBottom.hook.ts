import { useEffect, useState } from "react";

const PIN_THRESHOLD_PX = 48;

/** Keeps a scroll container at its end as its content or size changes, until the user scrolls up. */
export const useStickToBottom = () => {
  const [scroller, setScroller] = useState<HTMLElement | null>(null);
  const [content, setContent] = useState<HTMLElement | null>(null);

  useEffect(() => {
    if (!scroller || !content || typeof ResizeObserver === "undefined") return;

    let isPinned = true;
    const onScroll = () => {
      isPinned =
        scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <= PIN_THRESHOLD_PX;
    };
    const observer = new ResizeObserver(() => {
      if (isPinned) scroller.scrollTop = scroller.scrollHeight;
    });

    observer.observe(scroller);
    observer.observe(content);
    scroller.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      observer.disconnect();
      scroller.removeEventListener("scroll", onScroll);
    };
  }, [scroller, content]);

  return { scrollerRef: setScroller, contentRef: setContent };
};
