import { format, formatDistanceToNow } from "date-fns";

import { FALLBACK_VALUE } from "@/ui/constants";

/**
 * Formats a given date value into a human-readable string. If the value is invalid or not provided, it returns a fallback value.
 * @param value The date value to format. Can be a Date object, a string, a number, or null.
 * @param withTime Whether to include the time in the formatted output. Defaults to false.
 * @returns The formatted date string, or a fallback value if the input is invalid.
 */
/**
 * Parses a date-like value (Date, string, number) or undefined/null into a Date object.
 * Returns null when the input is missing or cannot be parsed.
 * @param value The value to parse.
 * @returns A valid Date or null.
 */
export const toDateOrNull = (value: Date | string | number | null | undefined): Date | null => {
  if (value === null || value === undefined || value === "") return null;
  const parsed = value instanceof Date ? value : new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
};

/**
 * Formats a given date value into a human-readable string.
 * Returns a fallback value when the input is missing, invalid, or the .NET default DateTime sentinel.
 * @param value The date value to format. Can be a Date object, a string, a number, or null/undefined.
 * @param withTime Whether to include the time in the formatted output. Defaults to false.
 * @returns The formatted date string, or a fallback value if the input is invalid.
 */
export const formatDate = (value?: Date | string | number | null, withTime: boolean = false) => {
  if (!value) return FALLBACK_VALUE;

  const date = value instanceof Date ? value : new Date(String(value));
  if (Number.isNaN(date.getTime())) return FALLBACK_VALUE;

  const formattedDate = withTime
    ? format(date, "dd MMM yyyy h:mm:ss a")
    : format(date, "dd MMM yyyy");

  // .NET default DateTime sentinel should not be shown in the UI.
  return formattedDate === "01 Jan 0001 12:00:00 AM" ? FALLBACK_VALUE : formattedDate;
};

/**
 * Formats a date value as a 12-hour clock time with seconds, for example "07:00:01 AM".
 * @param value The date value to format. Can be a Date object, a string, or a number.
 * @returns The formatted time in the browser's local time zone.
 */
export const formatTimeOfDay = (value: Date | string | number) =>
  format(value instanceof Date ? value : new Date(value), "hh:mm:ss a");

/**
 * Distance from now with a direction, for example "3 hours ago" or "in 2 days".
 */
export const formatRelativeTime = (value: Date | string) =>
  formatDistanceToNow(new Date(value), { addSuffix: true });
