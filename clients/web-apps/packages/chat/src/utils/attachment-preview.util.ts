import { type ChatPreviewFile } from "../components/ChatFilePreview";
import { unwrapAttachmentText } from "./attachment-text.util";
import { chatFileSize, toDataUrl } from "./chat-file.util";

/** The parts of an attached file the preview reads, whether it is still in the composer, sent, or restored. */
export type PreviewableAttachment = {
  name: string;
  type: string;
  contentType?: string;
  file?: File;
  content?: readonly { type: string }[];
};

export type AttachmentPreview = {
  file: ChatPreviewFile;
  /** A line shown under the header, for text that stands in for the original file. */
  notice?: string;
  /** Frees the object URLs made for the preview. */
  release: () => void;
};

const PDF_TYPE = "application/pdf";
const PDF_SIGNATURE = "%PDF-";
const PDF_SIGNATURE_WINDOW_BYTES = 1024;
const OFFICE_NAME = /\.(docx|xlsx|xls|ods)$/i;
const EXTRACTED_TEXT_NOTICE = "Text the assistant read from this file";

const TEXT_TYPE_BY_EXTENSION = new Map([
  ["txt", "text/plain"],
  ["md", "text/markdown"],
  ["csv", "text/csv"],
  ["tsv", "text/tab-separated-values"],
  ["json", "application/json"],
  ["xml", "application/xml"],
]);

const extensionOf = (name: string) => name.split(".").at(-1)?.toLowerCase() ?? "";

const textTypeOf = (attachment: PreviewableAttachment) =>
  TEXT_TYPE_BY_EXTENSION.get(extensionOf(attachment.name)) ??
  (attachment.file?.type || attachment.contentType || "text/plain");

const findPart = (attachment: PreviewableAttachment, type: string) =>
  attachment.content?.find((part) => part.type === type) as Record<string, string> | undefined;

const mimeTypeOf = (dataUrl: string) => /^data:([^;,]+)/.exec(dataUrl)?.[1] ?? "";

const dataUrlToBlob = (dataUrl: string) => {
  const bytes = Uint8Array.from(atob(dataUrl.slice(dataUrl.indexOf(",") + 1)), (char) =>
    char.charCodeAt(0),
  );
  return new Blob([bytes], { type: mimeTypeOf(dataUrl) });
};

const looksLikePdf = async (blob: Blob) =>
  (await blob.slice(0, PDF_SIGNATURE_WINDOW_BYTES).text()).includes(PDF_SIGNATURE);

const textOf = async (attachment: PreviewableAttachment) => {
  if (attachment.file) return attachment.file.text();
  const part = findPart(attachment, "text");
  return part ? unwrapAttachmentText(part.text ?? "") : null;
};

/**
 * Builds what the preview shows for an attachment, from the browser's copy of it. Word and
 * Excel files show their extracted text once sent, because the original is gone by then.
 */
export const buildAttachmentPreview = async (
  attachment: PreviewableAttachment,
): Promise<AttachmentPreview> => {
  const urls: string[] = [];
  const objectUrl = (blob: Blob) => {
    const url = URL.createObjectURL(blob);
    urls.push(url);
    return url;
  };
  const release = () => urls.forEach((url) => URL.revokeObjectURL(url));
  const { name, file } = attachment;
  const unavailable = (contentType: string) => ({
    file: { name, contentType, sizeBytes: file?.size ?? 0, url: null },
    release,
  });

  if (attachment.type === "image") {
    const dataUrl = findPart(attachment, "image")?.image;
    const blob = file ?? (dataUrl ? dataUrlToBlob(dataUrl) : null);
    if (!blob) return unavailable(attachment.contentType ?? "image/*");
    const contentType = blob.type || attachment.contentType || "image/*";
    return {
      file: { name, contentType, sizeBytes: blob.size, url: objectUrl(blob) },
      release,
    };
  }

  if (attachment.contentType === PDF_TYPE || extensionOf(name) === "pdf") {
    const dataUrl = findPart(attachment, "file")?.data;
    const source = file ?? (dataUrl ? dataUrlToBlob(dataUrl) : null);
    if (!source) return unavailable(PDF_TYPE);
    if (!(await looksLikePdf(source)))
      return {
        file: {
          name,
          contentType: "application/octet-stream",
          sizeBytes: source.size,
          url: objectUrl(source),
        },
        release,
      };
    const blob = new Blob([source], { type: PDF_TYPE });
    return {
      file: { name, contentType: PDF_TYPE, sizeBytes: blob.size, url: objectUrl(blob) },
      release,
    };
  }

  const isOffice = OFFICE_NAME.test(name);
  if (isOffice && file && file.type !== "text/plain")
    return {
      file: {
        name,
        contentType: file.type || attachment.contentType || "application/octet-stream",
        sizeBytes: file.size,
        url: objectUrl(file),
      },
      release,
    };

  const text = await textOf(attachment);
  if (text === null) return unavailable(attachment.contentType ?? "text/plain");
  const contentType = isOffice ? "text/plain" : textTypeOf(attachment);
  return {
    file: {
      name: isOffice ? `${name}.txt` : name,
      contentType,
      sizeBytes: chatFileSize(text),
      url: toDataUrl(contentType, text),
    },
    notice: isOffice ? EXTRACTED_TEXT_NOTICE : undefined,
    release,
  };
};
