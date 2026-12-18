import {
  type ChatPdfPagesProps,
  ChatZoomControls,
  DEFAULT_ZOOM_INDEX,
  PDF_UNAVAILABLE_MESSAGE,
  ZOOM_LEVELS,
  isTyping,
} from "@avplatform/chat";
import { Skeleton } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { useEffect, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";

import { useElementWidth } from "../hooks/useElementWidth.hook";

pdfjs.GlobalWorkerOptions.workerSrc = "/workspace/assets/pdf.worker.min.js";

const PAGE_PADDING = 32;

/** A read-only PDF preview that draws one page at a time, with Previous, Next and zoom. */
const HomeChatPdfDocument = ({ url, name }: ChatPdfPagesProps) => {
  const [scroller, setScroller] = useState<HTMLDivElement | null>(null);
  const width = useElementWidth(scroller);
  const [pageCount, setPageCount] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const [zoomIndex, setZoomIndex] = useState(DEFAULT_ZOOM_INDEX);
  const [isFailed, setIsFailed] = useState(false);

  useEffect(() => {
    if (!isTyping()) scroller?.focus({ preventScroll: true });
  }, [scroller]);

  return (
    <div className="flex h-full flex-col bg-sunken">
      <div
        ref={setScroller}
        role="region"
        tabIndex={0}
        aria-label={`Pages of ${name}`}
        className="min-h-0 flex-1 overflow-auto p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
      >
        {isFailed ? (
          <p className="p-2 text-sm text-muted-foreground">{PDF_UNAVAILABLE_MESSAGE}</p>
        ) : (
          width > 0 && (
            <Document
              file={url}
              loading={<Skeleton className="mx-auto h-96 w-full max-w-xl rounded-lg" />}
              error={null}
              onLoadSuccess={({ numPages }) => setPageCount(numPages)}
              onLoadError={() => setIsFailed(true)}
              onPassword={() => setIsFailed(true)}
            >
              <Page
                pageNumber={page}
                width={(width - PAGE_PADDING) * ZOOM_LEVELS[zoomIndex]!}
                renderTextLayer={false}
                renderAnnotationLayer={false}
                className="mx-auto w-fit shadow-sm"
                onRenderError={() => setIsFailed(true)}
              />
            </Document>
          )
        )}
      </div>
      {!isFailed && pageCount !== null && (
        <div className="flex shrink-0 items-center justify-center gap-2 border-t border-line bg-surface px-3 py-2 dark:bg-bg">
          <Button
            variant="outline"
            size="sm"
            disabled={page <= 1}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </Button>
          <span className="min-w-24 text-center text-xs tabular-nums text-muted-foreground">
            Page {page} of {pageCount}
          </span>
          <Button
            variant="outline"
            size="sm"
            disabled={page >= pageCount}
            onClick={() => setPage(page + 1)}
          >
            Next
          </Button>
          <ChatZoomControls zoomIndex={zoomIndex} onZoomIndexChange={setZoomIndex} />
        </div>
      )}
    </div>
  );
};

export default HomeChatPdfDocument;
