import type { FlowVersionHistoryDto } from "../dtos/agent-history-dto";

export type SettingsHistoryEntry = {
  id: string;
  number: number;
  savedAt: number;
  dateLabel: string;
  timeLabel: string;
};

export type SettingsHistoryDay = {
  date: string;
  startedAt: number;
  entries: SettingsHistoryEntry[];
};

const effectiveDate = (item: FlowVersionHistoryDto) => item.lastModifiedOn ?? item.createdOn;

const toTimestamp = (item: FlowVersionHistoryDto) => {
  const timestamp = new Date(effectiveDate(item)).getTime();
  return Number.isNaN(timestamp) ? 0 : timestamp;
};

/** Groups saved versions by day, newest first, numbering entries oldest = 1. */
export const groupSettingsHistoryByDay = (
  data: FlowVersionHistoryDto[] | undefined,
): SettingsHistoryDay[] => {
  if (!data?.length) return [];

  const sorted = [...data].sort((a, b) => toTimestamp(b) - toTimestamp(a));
  const total = sorted.length;
  const days = new Map<string, SettingsHistoryDay>();

  sorted.forEach((item, index) => {
    const savedAt = toTimestamp(item);
    const dateObj = new Date(savedAt);
    const valid = savedAt > 0;
    const dateLabel = valid
      ? dateObj.toLocaleDateString("en-US", {
          month: "short",
          day: "2-digit",
          year: "numeric",
        })
      : "Unknown date";
    const timeLabel = valid
      ? dateObj.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" })
      : "-";

    const day = days.get(dateLabel) ?? { date: dateLabel, startedAt: savedAt, entries: [] };
    day.entries.push({
      id: item.id,
      number: total - index,
      savedAt,
      dateLabel,
      timeLabel,
    });
    days.set(dateLabel, day);
  });

  return Array.from(days.values());
};
