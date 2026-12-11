/** Returns the lowercase bare http(s) origin, or null when the value is not one. */
export const normalizeWidgetOrigin = (value: string): string | null => {
  const trimmed = value.trim();
  if (!trimmed) return null;

  try {
    const url = new URL(trimmed);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    if (url.pathname !== "/" || url.search || url.hash || url.username || url.password) return null;
    return url.origin.toLowerCase();
  } catch {
    return null;
  }
};

/** Splits one textarea value into the non-empty origin lines the form stores. */
export const parseWidgetOrigins = (text: string): string[] =>
  text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

/** Joins the stored origins for the one-per-line textarea. */
export const formatWidgetOrigins = (origins: string[]): string => origins.join("\n");

/** Returns the deduplicated normalized origins, or null when one entry is not a bare origin. */
export const normalizeWidgetOrigins = (origins: string[]): string[] | null => {
  const normalized: string[] = [];
  for (const origin of origins) {
    const value = normalizeWidgetOrigin(origin);
    if (!value) return null;
    if (!normalized.includes(value)) normalized.push(value);
  }
  return normalized;
};
