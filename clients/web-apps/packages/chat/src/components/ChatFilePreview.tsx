import { Skeleton } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { FIELD_SURFACE, cn } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { Tooltip } from "@avplatform/ui/tooltip";
import { downloadBlob } from "@avplatform/ui/utils";
import {
  ArrowCounterClockwiseIcon,
  ArrowSquareOutIcon,
  CodeIcon,
  ColumnsIcon,
  CornersInIcon,
  CornersOutIcon,
  DownloadSimpleIcon,
  EyeIcon,
  FileImageIcon,
  MagnifyingGlassMinusIcon,
  MagnifyingGlassPlusIcon,
  PencilSimpleIcon,
  PrinterIcon,
  XIcon,
} from "@phosphor-icons/react";
import {
  type ComponentProps,
  type ComponentType,
  type KeyboardEvent,
  type MouseEvent,
  type RefObject,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

import {
  NOT_PREVIEWABLE_FILE_MESSAGE,
  SLIDE_PREVIEW_UNAVAILABLE_MESSAGE,
} from "../constants/chat-file.constant";
import {
  ChatPdfPagesContext,
  type ChatPdfPagesProps,
  PDF_UNAVAILABLE_MESSAGE,
} from "../constants/chat-pdf.constant";
import { chatProseComponents } from "../constants/chat-prose.constant";
import { PPTX_TYPE, formatFileSize, parseDelimited, readDataUrl } from "../utils/chat-file.util";
import { openHtmlInPreviewTab } from "../utils/chat-preview-host.util";
import { defaultComparePair, sortVersions } from "../utils/chat-version-diff.util";
import { escapeHtml } from "../utils/escape-html.util";
import { buildJsxAppPage } from "../utils/jsx-app.util";
import { officeKindOf } from "../utils/office-preview.util";
import { printArtifact } from "../utils/print-chat.util";
import { type ChatSelectionQuote } from "../utils/selection-quote.util";
import { pngFileName, svgToPngBlob } from "../utils/svg-image.util";
import { ChatCodeBlock } from "./ChatCodeBlock";
import { ChatCopyButton } from "./ChatCopyButton";
import { ChatDelimitedTable } from "./ChatDelimitedTable";
import { ChatHtmlPreviewFrame } from "./ChatHtmlPreviewFrame";
import { ChatIconButton } from "./ChatIconButton";
import { ChatJsxPreviewFrame } from "./ChatJsxPreviewFrame";
import { ChatOfficePreview } from "./ChatOfficePreview";
import { ChatQuoteSelectionButton } from "./ChatQuoteSelectionButton";
import { ChatSlideViewer } from "./ChatSlideViewer";
import { ChatVersionCompare } from "./ChatVersionCompare";

/** Where a PowerPoint deck's slide pictures come from; the app supplies the loaders. */
export type ChatSlideSource = {
  artifactId: string;
  /** Prepares the slides and answers how many there are. */
  loadCount: (artifactId: string) => Promise<number>;
  /** Loads one slide, numbered from 1, as a PNG. */
  loadSlide: (artifactId: string, number: number) => Promise<Blob>;
};

export type ChatPreviewFile = {
  name: string;
  contentType: string;
  sizeBytes: number;
  /** A URL the browser can load, such as a data: URL; null when the file can't be shown. */
  url: string | null;
  /** Where the slide pictures of a `.pptx` come from; without it the deck shows as not available. */
  slides?: ChatSlideSource;
};

export type ChatPreviewVersion = {
  id: string;
  versionNumber: number;
};

type ChatFilePreviewProps = {
  file: ChatPreviewFile | null;
  isLoading: boolean;
  onClose: () => void;
  /** Older and newer versions of the same file, by version number; the switcher hides for a single version. */
  versions?: ChatPreviewVersion[];
  /** ID of the version currently shown. */
  activeVersionId?: string;
  onSelectVersion?: (id: string) => void;
  /** Saves edited text as a new version; without it no edit button is shown. */
  onSaveVersion?: (body: string) => void | Promise<unknown>;
  /** True while the edited text is being saved. */
  isSavingVersion?: boolean;
  /** Reads one version's text; without it no Compare button is shown. */
  loadVersionText?: (id: string) => Promise<string | null>;
  /** Quotes selected text into the chat; without it no selection button is shown. */
  onQuoteSelection?: (quote: ChatSelectionQuote) => void;
  /** A line shown under the header, for text that stands in for the original file. */
  notice?: string;
};

const linkClassName =
  "inline-flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus [&_svg]:size-4";

const FILL = "position:fixed;inset:0;width:100%;height:100%;border:0";
const SANDBOXED_PAGE_TYPES = ["text/html", "text/jsx"];

const standalonePage = (file: ChatPreviewFile & { url: string }, body: string | null) => {
  const content = file.contentType.startsWith("image/")
    ? `<img src="${escapeHtml(file.url)}" alt="${escapeHtml(file.name)}" style="max-width:100%">`
    : file.contentType === "application/pdf"
      ? `<iframe src="${escapeHtml(file.url)}" style="${FILL}"></iframe>`
      : `<pre style="white-space:pre-wrap;font:13px/1.5 ui-monospace,monospace">${escapeHtml(body ?? "")}</pre>`;
  return `<!doctype html><meta charset="utf-8"><title>${escapeHtml(file.name)}</title><body style="margin:16px">${content}`;
};

const pointAtStandalonePage = (
  link: HTMLAnchorElement,
  file: ChatPreviewFile & { url: string },
) => {
  // IMPORTANT NOTE: the wrapper page's PDF frame is blocked by the production frame-src policy, so a PDF held as a blob URL opens directly.
  if (file.contentType === "application/pdf" && file.url.startsWith("blob:")) {
    link.href = file.url;
    return;
  }
  const pageUrl = URL.createObjectURL(
    new Blob([standalonePage(file, readDataUrl(file.url))], { type: "text/html" }),
  );
  link.href = pageUrl;
  setTimeout(() => URL.revokeObjectURL(pageUrl), 60_000);
};

// IMPORTANT NOTE: generated HTML is untrusted; it only ever runs through the isolated preview page.
const openInNewTab = (
  event: MouseEvent<HTMLAnchorElement>,
  file: ChatPreviewFile & { url: string },
) => {
  const body = readDataUrl(file.url);
  const type = file.contentType.toLowerCase();
  if (!SANDBOXED_PAGE_TYPES.includes(type) || body === null) {
    pointAtStandalonePage(event.currentTarget, file);
    return;
  }
  event.preventDefault();
  openHtmlInPreviewTab(type === "text/jsx" ? buildJsxAppPage(body, file.name) : body, file.name);
};

const ZOOM_LEVELS = [0.5, 0.75, 1, 1.25, 1.5, 2];

const useIsFullscreen = (ref: RefObject<HTMLElement>) => {
  const [isFullscreen, setIsFullscreen] = useState(false);
  useEffect(() => {
    const sync = () => setIsFullscreen(!!ref.current && document.fullscreenElement === ref.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, [ref]);
  return isFullscreen;
};

const SOURCE_LANGUAGES: Record<string, string> = {
  "text/html": "html",
  "text/jsx": "jsx",
  "image/svg+xml": "xml",
  "text/csv": "csv",
  "text/tab-separated-values": "tsv",
  "text/markdown": "markdown",
  "application/json": "json",
  "application/xml": "xml",
};

const SourcePre = (props: ComponentProps<"pre">) => (
  <pre {...props} className="h-full overflow-auto p-6 font-mono text-[13px] leading-6 text-ink" />
);

const SourceCode = (props: ComponentProps<"code">) => <code {...props} />;

const SOURCE_COMPONENTS = { Pre: SourcePre, Code: SourceCode };

const PdfFrame = ({ file }: { file: ChatPreviewFile & { url: string } }) => {
  const [isBlocked, setIsBlocked] = useState(false);
  useLayoutEffect(() => {
    // IMPORTANT NOTE: the production frame-src policy blocks the PDF frame without an error; the policy-violation event is the only signal.
    const onViolation = (event: SecurityPolicyViolationEvent) => {
      if (event.effectiveDirective === "frame-src" || event.effectiveDirective === "child-src")
        setIsBlocked(true);
    };
    document.addEventListener("securitypolicyviolation", onViolation);
    return () => document.removeEventListener("securitypolicyviolation", onViolation);
  }, []);
  if (isBlocked)
    return <p className="p-6 text-sm text-muted-foreground">{PDF_UNAVAILABLE_MESSAGE}</p>;
  return <iframe src={file.url} title={file.name} className="size-full border-0" />;
};

/** Text bodies render as DOM and print to PDF; binaries and sandboxed pages use Download or a new tab. */
const isPrintableType = (file: ChatPreviewFile) => {
  const type = file.contentType.toLowerCase();
  return type.startsWith("text/") || type === "application/json" || type === "application/xml";
};

const officeKindOfFile = (file: { url: string; contentType: string }) =>
  file.url.startsWith("data:") ? officeKindOf(file.contentType) : null;

const isSlideDeck = (file: { contentType: string }) => file.contentType.toLowerCase() === PPTX_TYPE;

const renderFileBody = (
  file: ChatPreviewFile & { url: string },
  PdfPages: ComponentType<ChatPdfPagesProps> | null,
) => {
  if (isSlideDeck(file))
    return file.slides ? (
      <ChatSlideViewer key={file.slides.artifactId} source={file.slides} />
    ) : (
      <p className="p-6 text-sm text-muted-foreground">{SLIDE_PREVIEW_UNAVAILABLE_MESSAGE}</p>
    );
  const officeKind = officeKindOfFile(file);
  if (officeKind)
    return <ChatOfficePreview key={file.url} name={file.name} url={file.url} kind={officeKind} />;
  const body = readDataUrl(file.url);
  const type = file.contentType.toLowerCase();

  if (type.startsWith("image/"))
    return (
      <div className="flex h-full items-center justify-center overflow-auto p-6">
        <img src={file.url} alt={file.name} className="max-h-full max-w-full" />
      </div>
    );
  if (type === "application/pdf")
    return PdfPages ? (
      <PdfPages key={file.url} url={file.url} name={file.name} />
    ) : (
      <PdfFrame key={file.url} file={file} />
    );
  if (body === null) return null;
  if (type === "text/html") return <ChatHtmlPreviewFrame html={body} title={file.name} />;
  if (type === "text/jsx") return <ChatJsxPreviewFrame source={body} title={file.name} />;
  if (type === "text/csv" || type === "text/tab-separated-values")
    return <ChatDelimitedTable rows={parseDelimited(body, type === "text/csv" ? "," : "\t")} />;
  if (type === "text/markdown")
    return (
      <div
        data-artifact-print
        className="h-full overflow-auto px-6 py-5 text-sm leading-6 text-ink"
      >
        <Markdown remarkPlugins={[remarkGfm]} components={chatProseComponents}>
          {body}
        </Markdown>
      </div>
    );
  if (type.startsWith("text/") || type === "application/json" || type === "application/xml")
    return (
      <pre
        data-artifact-print
        className="h-full overflow-auto whitespace-pre-wrap break-words p-6 font-mono text-[13px] leading-6 text-ink"
      >
        {body}
      </pre>
    );
  return null;
};

/** A generated file: rendered by type in a sandbox, with its source and copy for text files, download, open in a new tab and close. */
export const ChatFilePreview = ({
  file,
  isLoading,
  onClose,
  versions = [],
  activeVersionId,
  onSelectVersion,
  onSaveVersion,
  isSavingVersion,
  loadVersionText,
  onQuoteSelection,
  notice,
}: ChatFilePreviewProps) => {
  const loadable = file?.url ? { ...file, url: file.url } : null;
  const language = loadable && SOURCE_LANGUAGES[loadable.contentType.toLowerCase()];
  const isSlides = !!loadable && isSlideDeck(loadable);
  const PdfPages = useContext(ChatPdfPagesContext);
  const hasPdfPages =
    !!loadable && !!PdfPages && loadable.contentType.toLowerCase() === "application/pdf";
  const isOffice = !!loadable && (isSlides || officeKindOfFile(loadable) !== null);
  const body = loadable && !isOffice ? readDataUrl(loadable.url) : null;
  const source = language && body !== null ? body : null;
  const isTextual =
    !!loadable &&
    body !== null &&
    (loadable.contentType.toLowerCase().startsWith("text/") || !!language);
  const canEdit = !!onSaveVersion && isTextual;
  const canCompare = !!loadVersionText && isTextual && versions.length > 1;
  const [draft, setDraft] = useState<string | null>(null);
  const [compare, setCompare] = useState<{ leftId: string; rightId: string } | null>(null);
  useEffect(() => {
    setDraft(null);
    setCompare(null);
  }, [loadable?.url]);
  const isEditing = draft !== null && canEdit;
  const isComparing = compare !== null && canCompare;
  const toggleCompare = () =>
    setCompare(
      isComparing || !activeVersionId ? null : defaultComparePair(versions, activeVersionId),
    );
  const saveDraft = () => {
    if (draft !== null) void onSaveVersion?.(draft);
  };
  const latestVersion = versions.reduce<ChatPreviewVersion | null>(
    (latest, version) =>
      !latest || version.versionNumber > latest.versionNumber ? version : latest,
    null,
  );
  const canRestore = canEdit && !!latestVersion && latestVersion.id !== activeVersionId;
  const isSvg = loadable?.contentType.toLowerCase() === "image/svg+xml" && body !== null;
  const downloadPng = async () => {
    if (!loadable || body === null) return;
    downloadBlob(await svgToPngBlob(body), pngFileName(loadable.name));
  };
  const [sourceShownFor, setSourceShownFor] = useState<string | null>(null);
  const showsSource = source !== null && sourceShownFor === loadable?.url;
  const isPrintable =
    !!loadable &&
    body !== null &&
    !isEditing &&
    !isComparing &&
    !showsSource &&
    isPrintableType(loadable);
  const [zoomFor, setZoomFor] = useState({ url: "", index: ZOOM_LEVELS.indexOf(1) });
  const zoomIndex = zoomFor.url === loadable?.url ? zoomFor.index : ZOOM_LEVELS.indexOf(1);
  const zoom = ZOOM_LEVELS[zoomIndex]!;
  const zoomTo = (index: number) => setZoomFor({ url: loadable!.url, index });
  const sectionRef = useRef<HTMLElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const quoteSelection = (quote: ChatSelectionQuote) => {
    if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
    onQuoteSelection?.(quote);
  };
  const canQuote =
    !!onQuoteSelection &&
    !!loadable &&
    (showsSource ||
      (isPrintable && !SANDBOXED_PAGE_TYPES.includes(loadable.contentType.toLowerCase())));
  const isFullscreen = useIsFullscreen(sectionRef);
  const toggleFullscreen = () =>
    void (
      isFullscreen ? document.exitFullscreen() : sectionRef.current?.requestFullscreen()
    )?.catch(() => {});
  const closeOnEscape = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape" && !event.defaultPrevented && !document.fullscreenElement) onClose();
  };
  const fileBody = showsSource ? (
    <ChatCodeBlock components={SOURCE_COMPONENTS} language={language!} code={source} />
  ) : (
    loadable && renderFileBody(loadable, PdfPages)
  );

  return (
    <section
      ref={sectionRef}
      aria-label={file ? `Preview of ${file.name}` : "File preview"}
      className="flex h-full min-h-0 flex-col bg-surface dark:bg-bg"
      onKeyDown={isSlides || hasPdfPages ? closeOnEscape : undefined}
    >
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line pl-4 pr-2">
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-sm font-medium text-ink">
            {file?.name ?? (isLoading ? "Loading file…" : "File unavailable")}
          </h2>
        </div>
        {file && (
          <span className="shrink-0 text-xs text-muted-foreground">
            {formatFileSize(file.sizeBytes)}
          </span>
        )}
        {versions.length > 1 && !isComparing && (
          <Tooltip content="Artifact version" side="bottom">
            <select
              value={activeVersionId ?? ""}
              onChange={(event) => onSelectVersion?.(event.target.value)}
              aria-label="Artifact version"
              className={cn(FIELD_SURFACE, "h-8 shrink-0 px-1 text-xs")}
            >
              {sortVersions(versions).map((version) => (
                <option key={version.id} value={version.id}>
                  v{version.versionNumber}
                </option>
              ))}
            </select>
          </Tooltip>
        )}
        {source !== null && !isComparing && (
          <>
            <ChatIconButton
              label={showsSource ? "Show preview" : "Show code"}
              onClick={() => setSourceShownFor(showsSource ? null : loadable!.url)}
            >
              {showsSource ? <EyeIcon /> : <CodeIcon />}
            </ChatIconButton>
            <ChatCopyButton text={source} label="Copy code" />
          </>
        )}
        {isEditing ? (
          <>
            <Button variant="ghost" size="sm" onClick={() => setDraft(null)}>
              Cancel
            </Button>
            <Button size="sm" disabled={isSavingVersion || draft === body} onClick={saveDraft}>
              {isSavingVersion ? "Saving…" : "Save as new version"}
            </Button>
          </>
        ) : (
          <>
            {canCompare && (
              <Tooltip
                content={isComparing ? "Close compare" : "Compare two versions"}
                side="bottom"
              >
                <Button
                  variant="outline"
                  size="sm"
                  className="gap-1.5 [&_svg]:size-3.5"
                  aria-label={isComparing ? "Close compare" : "Compare"}
                  onClick={toggleCompare}
                >
                  <ColumnsIcon />
                  <span className="hidden sm:inline">
                    {isComparing ? "Close compare" : "Compare"}
                  </span>
                </Button>
              </Tooltip>
            )}
            {canRestore && !isComparing && (
              <Tooltip content="Save this version again as the latest" side="bottom">
                <span className="inline-flex">
                  <Button
                    variant="outline"
                    size="sm"
                    className="gap-1.5 [&_svg]:size-3.5"
                    disabled={isSavingVersion}
                    onClick={() => void onSaveVersion?.(body!)}
                  >
                    <ArrowCounterClockwiseIcon />
                    {isSavingVersion ? "Restoring…" : "Restore"}
                  </Button>
                </span>
              </Tooltip>
            )}
            {canEdit && !isComparing && (
              <ChatIconButton label="Edit file" onClick={() => setDraft(body)}>
                <PencilSimpleIcon />
              </ChatIconButton>
            )}
            {loadable && (
              <>
                <div
                  className={cn(
                    "hidden items-center",
                    !isComparing && !isSlides && !hasPdfPages && "sm:flex",
                  )}
                >
                  <ChatIconButton
                    label="Zoom out"
                    disabled={zoomIndex === 0}
                    onClick={() => zoomTo(zoomIndex - 1)}
                  >
                    <MagnifyingGlassMinusIcon />
                  </ChatIconButton>
                  <Tooltip content="Reset zoom" side="bottom">
                    <button
                      type="button"
                      aria-label="Reset zoom"
                      onClick={() => zoomTo(ZOOM_LEVELS.indexOf(1))}
                      className="h-8 min-w-11 rounded-lg px-1 text-xs tabular-nums text-muted-foreground transition-colors hover:bg-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                    >
                      {Math.round(zoom * 100)}%
                    </button>
                  </Tooltip>
                  <ChatIconButton
                    label="Zoom in"
                    disabled={zoomIndex === ZOOM_LEVELS.length - 1}
                    onClick={() => zoomTo(zoomIndex + 1)}
                  >
                    <MagnifyingGlassPlusIcon />
                  </ChatIconButton>
                </div>
                {document.fullscreenEnabled && (
                  <ChatIconButton
                    label={isFullscreen ? "Exit full screen" : "Full screen"}
                    onClick={toggleFullscreen}
                  >
                    {isFullscreen ? <CornersInIcon /> : <CornersOutIcon />}
                  </ChatIconButton>
                )}
                <Tooltip content="Download" side="bottom">
                  <a
                    href={loadable.url}
                    download={loadable.name}
                    aria-label={`Download ${loadable.name}`}
                    className={linkClassName}
                  >
                    <DownloadSimpleIcon />
                  </a>
                </Tooltip>
                {isSvg && !isComparing && (
                  <ChatIconButton
                    label="Download as PNG"
                    onClick={() =>
                      void downloadPng().catch(() => toast.error("Couldn't create the PNG."))
                    }
                  >
                    <FileImageIcon />
                  </ChatIconButton>
                )}
                {fileBody && !isOffice && (
                  <Tooltip content="Open in new tab" side="bottom">
                    <a
                      href="about:blank"
                      target="_blank"
                      rel="noopener noreferrer"
                      onClick={(event) => openInNewTab(event, loadable)}
                      aria-label={`Open ${loadable.name} in a new tab`}
                      className={linkClassName}
                    >
                      <ArrowSquareOutIcon />
                    </a>
                  </Tooltip>
                )}
                {isPrintable && (
                  <ChatIconButton
                    label="Print or save as PDF"
                    onClick={() =>
                      void printArtifact(loadable.name, sectionRef.current ?? document).catch(
                        () => {},
                      )
                    }
                  >
                    <PrinterIcon />
                  </ChatIconButton>
                )}
              </>
            )}
          </>
        )}
        <ChatIconButton label="Close preview" onClick={onClose}>
          <XIcon />
        </ChatIconButton>
      </header>
      {notice && file && !isLoading && (
        <p className="shrink-0 border-b border-line bg-sunken px-4 py-1.5 text-xs text-muted-foreground">
          {notice}
        </p>
      )}
      <div className="relative min-h-0 flex-1 overflow-hidden">
        {isLoading ? (
          <div role="status" aria-label="Loading preview" className="space-y-3 p-6">
            <Skeleton className="h-6 w-1/2 rounded" />
            <Skeleton className="h-40 w-full rounded-xl" />
          </div>
        ) : isComparing && compare && loadVersionText ? (
          <ChatVersionCompare
            versions={versions}
            leftId={compare.leftId}
            rightId={compare.rightId}
            onChange={setCompare}
            loadVersionText={loadVersionText}
          />
        ) : isEditing ? (
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            aria-label={`Edit ${file?.name ?? "file"}`}
            spellCheck={false}
            className="h-full w-full resize-none bg-surface p-6 font-mono text-[13px] leading-6 text-ink focus:outline-none"
          />
        ) : fileBody ? (
          <>
            <div
              ref={bodyRef}
              className="origin-top-left"
              style={{
                width: `${100 / zoom}%`,
                height: `${100 / zoom}%`,
                transform: zoom === 1 ? undefined : `scale(${zoom})`,
              }}
            >
              {fileBody}
            </div>
            {canQuote && (
              <ChatQuoteSelectionButton
                bodyRef={bodyRef}
                fileName={loadable.name}
                onQuote={quoteSelection}
              />
            )}
          </>
        ) : (
          <p className="p-6 text-sm text-muted-foreground">
            {loadable ? NOT_PREVIEWABLE_FILE_MESSAGE : "This file can't be previewed."}
          </p>
        )}
      </div>
    </section>
  );
};
