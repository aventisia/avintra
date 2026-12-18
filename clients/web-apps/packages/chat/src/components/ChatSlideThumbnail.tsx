import { useEffect, useState } from "react";

import { SLIDE_HEIGHT, SLIDE_WIDTH } from "../utils/slide-deck.util";
import { ChatHtmlPreviewFrame } from "./ChatHtmlPreviewFrame";

export const THUMBNAIL_WIDTH = 128;
const THUMBNAIL_SCALE = THUMBNAIL_WIDTH / SLIDE_WIDTH;

type ChatSlideThumbnailProps = {
  page: string;
  title: string;
};

/** A small picture of one slide; its page loads only once the thumbnail scrolls into view. */
export const ChatSlideThumbnail = ({ page, title }: ChatSlideThumbnailProps) => {
  const [element, setElement] = useState<HTMLDivElement | null>(null);
  const [isVisible, setIsVisible] = useState(typeof IntersectionObserver === "undefined");

  useEffect(() => {
    if (!element || isVisible) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) setIsVisible(true);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [element, isVisible]);

  return (
    <div
      ref={setElement}
      className="pointer-events-none overflow-hidden rounded-[3px] bg-white"
      style={{ width: THUMBNAIL_WIDTH, height: SLIDE_HEIGHT * THUMBNAIL_SCALE }}
    >
      {isVisible && (
        <div
          className="origin-top-left"
          style={{
            width: SLIDE_WIDTH,
            height: SLIDE_HEIGHT,
            transform: `scale(${THUMBNAIL_SCALE})`,
          }}
        >
          <ChatHtmlPreviewFrame html={page} title={title} />
        </div>
      )}
    </div>
  );
};
