import { DOCX_TYPE, PPTX_TYPE, XLSX_TYPE } from "./chat-file.util";
import { type SheetPreview, readWorkbookPreview } from "./sheet-preview.util";
import { type SlidePreview, readSlidesPreview } from "./slide-preview.util";
import { buildWordPage } from "./word-preview.util";

const MAX_UNPACKED_BYTES = 100 * 1024 * 1024;

export type OfficeKind = "word" | "excel" | "powerpoint";

export type OfficePreviewData =
  | { kind: "word"; html: string }
  | { kind: "excel"; sheets: SheetPreview[] }
  | { kind: "powerpoint"; slides: SlidePreview[] };

const OFFICE_KINDS: Record<string, OfficeKind> = {
  [DOCX_TYPE]: "word",
  [XLSX_TYPE]: "excel",
  [PPTX_TYPE]: "powerpoint",
};

/** The Office family a content type belongs to, or null for every other file. */
export const officeKindOf = (contentType: string): OfficeKind | null =>
  OFFICE_KINDS[contentType.toLowerCase()] ?? null;

/** The bytes a `data:` URL carries, or null for any other URL. */
export const dataUrlToBytes = (url: string): Uint8Array | null => {
  const comma = url.indexOf(",");
  if (!url.startsWith("data:") || comma < 0) return null;
  const payload = url.slice(comma + 1);
  if (!url.slice(0, comma).endsWith(";base64"))
    return new TextEncoder().encode(decodeURIComponent(payload));
  return Uint8Array.from(atob(payload), (char) => char.charCodeAt(0));
};

// IMPORTANT NOTE: this sums the sizes the archive declares for itself, so it stops an honest oversized file but not a crafted archive that understates them; the browser's own limits are the backstop for those.
const declaredUnpackedSize = (bytes: Uint8Array) => {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = bytes.length - 22;
  while (end >= 0 && end >= bytes.length - 65557 && view.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0 || view.getUint32(end, true) !== 0x06054b50) return Number.POSITIVE_INFINITY;
  let total = 0;
  let entry = view.getUint32(end + 16, true);
  for (let n = view.getUint16(end + 10, true); n > 0; n--) {
    if (entry + 46 > bytes.length || view.getUint32(entry, true) !== 0x02014b50)
      return Number.POSITIVE_INFINITY;
    total += view.getUint32(entry + 24, true);
    entry +=
      46 +
      view.getUint16(entry + 28, true) +
      view.getUint16(entry + 30, true) +
      view.getUint16(entry + 32, true);
  }
  return total;
};

/** Reads an Office file into what its preview shows; rejects when the file cannot be read. */
export const readOfficePreview = async (
  bytes: Uint8Array,
  kind: OfficeKind,
): Promise<OfficePreviewData> => {
  if (bytes.length === 0) throw new Error("The file is empty.");
  if (declaredUnpackedSize(bytes) > MAX_UNPACKED_BYTES)
    throw new Error("The file is too large to preview.");
  if (kind === "word") return { kind, html: await buildWordPage(bytes) };
  if (kind === "excel") return { kind, sheets: await readWorkbookPreview(bytes) };
  return { kind, slides: await readSlidesPreview(bytes) };
};
