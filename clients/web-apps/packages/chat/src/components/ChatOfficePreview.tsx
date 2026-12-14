import { Skeleton } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import { CaretLeftIcon, CaretRightIcon } from "@phosphor-icons/react";
import { useState } from "react";

import { NOT_PREVIEWABLE_FILE_MESSAGE } from "../constants/chat-file.constant";
import { useOfficePreview } from "../hooks/useOfficePreview.hook";
import { type OfficeKind } from "../utils/office-preview.util";
import { MAX_SHEET_ROWS, type SheetPreview } from "../utils/sheet-preview.util";
import { type SlidePreview } from "../utils/slide-preview.util";
import { ChatDelimitedTable } from "./ChatDelimitedTable";
import { ChatHtmlPreviewFrame } from "./ChatHtmlPreviewFrame";
import { ChatIconButton } from "./ChatIconButton";

const Sheets = ({ sheets }: { sheets: SheetPreview[] }) => {
  const [active, setActive] = useState(0);
  const sheet = sheets[Math.min(active, sheets.length - 1)]!;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div
        role="tablist"
        aria-label="Sheets"
        className="flex shrink-0 gap-1 overflow-x-auto border-b border-line bg-sunken px-3 pt-2"
      >
        {sheets.map((item, index) => (
          <button
            key={index}
            type="button"
            role="tab"
            aria-selected={item === sheet}
            onClick={() => setActive(index)}
            className={cn(
              "whitespace-nowrap rounded-t-lg px-3 py-1.5 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
              item === sheet
                ? "bg-surface font-medium text-ink dark:bg-bg"
                : "text-muted-foreground hover:text-ink",
            )}
          >
            {item.name}
          </button>
        ))}
      </div>
      {sheet.rows.length === 0 ? (
        <p className="p-6 text-sm text-muted-foreground">This sheet is empty.</p>
      ) : (
        <div className="min-h-0 flex-1">
          <ChatDelimitedTable rows={sheet.rows} />
        </div>
      )}
      {sheet.totalRows > MAX_SHEET_ROWS && (
        <p className="shrink-0 border-t border-line bg-sunken px-4 py-1.5 text-xs text-muted-foreground">
          Showing the first {MAX_SHEET_ROWS.toLocaleString()} of {sheet.totalRows.toLocaleString()}{" "}
          rows. Download the file to see them all.
        </p>
      )}
    </div>
  );
};

const Slides = ({ slides }: { slides: SlidePreview[] }) => {
  const [active, setActive] = useState(0);
  const index = Math.min(active, slides.length - 1);
  const slide = slides[index]!;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center justify-center gap-2 border-b border-line bg-sunken px-3 py-1.5">
        <ChatIconButton
          label="Previous slide"
          disabled={index === 0}
          onClick={() => setActive(index - 1)}
        >
          <CaretLeftIcon />
        </ChatIconButton>
        <span aria-live="polite" className="min-w-16 text-center text-sm text-ink-2">
          {index + 1} of {slides.length}
        </span>
        <ChatIconButton
          label="Next slide"
          disabled={index === slides.length - 1}
          onClick={() => setActive(index + 1)}
        >
          <CaretRightIcon />
        </ChatIconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <article className="mx-auto max-w-3xl rounded-xl border border-line bg-surface p-8 dark:bg-fill/40">
          {slide.title && <h2 className="mb-4 text-xl font-semibold text-ink">{slide.title}</h2>}
          {slide.lines.length > 0 ? (
            <ul className="list-disc space-y-2 pl-5 text-sm leading-6 text-ink">
              {slide.lines.map((line, lineIndex) => (
                <li key={lineIndex} className="whitespace-pre-wrap">
                  {line}
                </li>
              ))}
            </ul>
          ) : (
            !slide.title && <p className="text-sm text-muted-foreground">This slide has no text.</p>
          )}
        </article>
      </div>
    </div>
  );
};

type ChatOfficePreviewProps = {
  name: string;
  /** A `data:` URL holding the file's bytes. */
  url: string;
  kind: OfficeKind;
};

/** A read-only preview of a generated Word, Excel or PowerPoint file, built in the browser. */
export const ChatOfficePreview = ({ name, url, kind }: ChatOfficePreviewProps) => {
  const state = useOfficePreview(url, kind);
  if (state.status === "loading")
    return (
      <div role="status" aria-label="Loading preview" className="space-y-3 p-6">
        <Skeleton className="h-6 w-1/2 rounded" />
        <Skeleton className="h-40 w-full rounded-xl" />
      </div>
    );
  if (state.status === "error")
    return <p className="p-6 text-sm text-muted-foreground">{NOT_PREVIEWABLE_FILE_MESSAGE}</p>;
  const { data } = state;
  if (data.kind === "word") return <ChatHtmlPreviewFrame html={data.html} title={name} />;
  if (data.kind === "excel") return <Sheets key={url} sheets={data.sheets} />;
  return <Slides key={url} slides={data.slides} />;
};
