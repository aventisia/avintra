import { useEffect, useState } from "react";

/** The element's current width in pixels, kept up to date as it resizes; 0 until measured. */
export const useElementWidth = (element: HTMLElement | null) => {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);
  return width;
};
