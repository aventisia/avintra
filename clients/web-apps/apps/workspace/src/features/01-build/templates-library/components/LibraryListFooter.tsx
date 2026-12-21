import { LoadingSpinner } from "@avplatform/ui";
import { useEffect, useRef } from "react";

import { LIBRARY_ROW_LABELS } from "../constants/library.constant";

type LibraryListFooterProps = {
  shownCount: number;
  totalCount: number;
  onLoadMore: () => void;
};

const LoadMoreSentinel = ({ onVisible }: { onVisible: () => void }) => {
  const ref = useRef<HTMLDivElement>(null);
  const onVisibleRef = useRef(onVisible);
  onVisibleRef.current = onVisible;

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      ([entry]) => entry?.isIntersecting && onVisibleRef.current(),
      { rootMargin: "200px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={ref} aria-hidden className="flex h-6 justify-center">
      <LoadingSpinner className="size-4 text-muted-foreground" />
    </div>
  );
};

/**
 * The count of templates shown, and while more remain, a spinner that loads the next batch
 * when it scrolls into view.
 */
export const LibraryListFooter = ({
  shownCount,
  totalCount,
  onLoadMore,
}: LibraryListFooterProps) => (
  <div className="flex flex-col items-center gap-2">
    {shownCount < totalCount && (
      // IMPORTANT NOTE: Remounting after each batch re-checks visibility when a batch doesn't fill the screen.
      <LoadMoreSentinel key={shownCount} onVisible={onLoadMore} />
    )}
    <p role="status" className="text-hint text-muted-foreground">
      Showing <span className="font-mono font-medium tabular-nums text-ink">{shownCount}</span> of{" "}
      <span className="font-mono font-medium tabular-nums text-ink">{totalCount}</span>{" "}
      {totalCount === 1 ? LIBRARY_ROW_LABELS.singular : LIBRARY_ROW_LABELS.plural}
    </p>
  </div>
);
