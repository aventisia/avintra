/** One user-defined personal-data category saved on a VoiceAgent. */
export type VoiceRedactionCategory = {
  name: string;
};

/** Max categories per agent; mirrors VoiceRedactionSettings.MaxCategories. */
export const MAX_REDACTION_CATEGORIES = 25;
/** Max category-name length; mirrors VoiceRedactionSettings.MaxNameLength. */
export const MAX_REDACTION_NAME_LENGTH = 40;

const asRecord = (value: unknown): Record<string, unknown> | null =>
  typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;

/** Converts a saved category list into name-only rules. */
export const normalizeRedactionCategories = (value: unknown): VoiceRedactionCategory[] => {
  if (!Array.isArray(value)) return [];

  const rules: VoiceRedactionCategory[] = [];
  const names = new Set<string>();

  for (const entry of value) {
    if (rules.length >= MAX_REDACTION_CATEGORIES) break;

    const record = asRecord(entry);
    const name =
      typeof entry === "string"
        ? entry.trim()
        : typeof record?.name === "string"
          ? record.name.trim()
          : "";
    if (!name || names.has(name.toLowerCase())) continue;

    names.add(name.toLowerCase());
    rules.push({ name });
  }

  return rules;
};

/** Returns the effective category count after trimming, deduplication, and capping. */
export const redactionCategoryCount = (value: unknown): number =>
  normalizeRedactionCategories(value).length;

/** Whether the redaction model config carries both a provider and a model. */
export const hasRedactionModel = (value: unknown): boolean => {
  const record = asRecord(value);
  return (
    typeof record?.provider === "string" &&
    record.provider.trim().length > 0 &&
    typeof record?.model === "string" &&
    record.model.trim().length > 0
  );
};

/** Returns the marker written into redacted text for a category. */
export const redactionMarker = (name: string): string => `[REDACTED:${name.trim()}]`;

/** Returns the first publish-blocking category-list error, or null when the list is valid. */
export const validateRedactionCategories = (value: unknown): string | null => {
  if (!Array.isArray(value)) return null;
  if (value.length > MAX_REDACTION_CATEGORIES)
    return `Use ${MAX_REDACTION_CATEGORIES} categories or fewer.`;

  const names = new Set<string>();
  for (const entry of value) {
    const record = asRecord(entry);
    const name =
      typeof entry === "string"
        ? entry.trim()
        : typeof record?.name === "string"
          ? record.name.trim()
          : "";
    if (!name) return "Give every category a name.";
    if (name.length > MAX_REDACTION_NAME_LENGTH)
      return `Use ${MAX_REDACTION_NAME_LENGTH} characters or fewer for a category name.`;
    if (names.has(name.toLowerCase())) return "Another category already uses this name.";
    names.add(name.toLowerCase());
  }
  return null;
};

/** Returns the first validation message for a category, or null when it can be saved. */
export const validateRedactionCategory = (
  category: VoiceRedactionCategory,
  others: VoiceRedactionCategory[],
): string | null => {
  const name = category.name.trim();
  if (!name) return "Give the category a name.";
  if (name.length > MAX_REDACTION_NAME_LENGTH)
    return `Use ${MAX_REDACTION_NAME_LENGTH} characters or fewer for the name.`;
  if (others.some((other) => other.name.trim().toLowerCase() === name.toLowerCase()))
    return "Another category already uses this name.";
  return null;
};
