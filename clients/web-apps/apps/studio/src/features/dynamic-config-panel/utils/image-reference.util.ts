/** Common web image types accepted as Image AI reference input. */
export const IMAGE_REFERENCE_MIME_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;

/** Shared message shown when a picked file is not an accepted reference type. */
export const IMAGE_REFERENCE_REJECT_MESSAGE =
  "Only PNG, JPEG and WebP images can be used as reference images.";

/** At most 4 reference images and 10 MB total per run, enforced everywhere. */
export const IMAGE_REFERENCE_MAX_COUNT = 4;
export const IMAGE_REFERENCE_MAX_TOTAL_BYTES = 10 * 1024 * 1024;

/** One shared message for the count/total-size caps, shown before any provider call. */
export const IMAGE_REFERENCE_LIMIT_MESSAGE =
  "You can attach up to 4 reference images with a combined size of 10 MB.";

/** Empty prompts are rejected in the Test tab and the runner with this message. */
export const IMAGE_EMPTY_PROMPT_MESSAGE = "Enter a prompt first.";

/** Reference URLs are fetched server-side; plain http and local files are refused. */
export const IMAGE_REFERENCE_URL_MESSAGE = "Only https:// image URLs are accepted as references.";

/** Reports whether a picked file can be sent as a reference image. */
export function isSupportedImageReference(file: File): boolean {
  return (IMAGE_REFERENCE_MIME_TYPES as readonly string[]).includes(file.type);
}

/** Returns a readable error for an invalid reference URL, or null when it is accepted. */
export function validateImageReferenceUrl(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed || isDataUrlReference(trimmed)) return null;

  try {
    if (new URL(trimmed).protocol !== "https:") return IMAGE_REFERENCE_URL_MESSAGE;
  } catch {
    return IMAGE_REFERENCE_URL_MESSAGE;
  }

  // The server sniffs the downloaded bytes; catch the obvious SVG case early.
  if (/\.svg(?:[?#]|$)/i.test(trimmed)) return IMAGE_REFERENCE_REJECT_MESSAGE;
  return null;
}

/** Reports whether a reference string is an inline data URL rather than a remote URL. */
export function isDataUrlReference(value: string): boolean {
  return value.trim().toLowerCase().startsWith("data:");
}

/** Returns the file extension to use when downloading a result image. */
export function imageExtensionFor(mimeType?: string | null): string {
  if (mimeType === "image/jpeg") return "jpg";
  if (mimeType === "image/webp") return "webp";
  return "png";
}

/** Totals the byte size of picked reference files. */
export function totalReferenceBytes(files: File[]): number {
  return files.reduce((total, file) => total + file.size, 0);
}

/** Trims a provider error to its first actionable sentence. */
export function trimImageErrorToFirstSentence(message: string): string {
  const text = extractImageErrorMessage(message).trim();
  if (!text) return message.trim();
  const end = text.search(/[.!?](\s|$)/);
  if (end < 0) return text;
  return text.slice(0, end + 1).trim();
}

/** Unwraps quota-style JSON blobs to the inner message when present. */
function extractImageErrorMessage(message: string): string {
  const trimmed = message.trim();
  if (!trimmed.startsWith("{") && !trimmed.startsWith("[")) return trimmed;
  try {
    const parsed: unknown = JSON.parse(trimmed);
    const found = findErrorMessage(parsed);
    return typeof found === "string" && found.trim() ? found.trim() : trimmed;
  } catch {
    return trimmed;
  }
}

function findErrorMessage(value: unknown): string | null {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) {
    for (const item of value) {
      const found = findErrorMessage(item);
      if (found) return found;
    }
    return null;
  }
  if (value !== null && typeof value === "object") {
    const record = value as Record<string, unknown>;
    for (const key of ["message", "detail", "error"]) {
      if (key in record) {
        const found = findErrorMessage(record[key]);
        if (found) return found;
      }
    }
  }
  return null;
}
