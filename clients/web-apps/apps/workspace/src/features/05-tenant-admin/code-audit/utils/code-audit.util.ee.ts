import { CODE_AUDIT_OUTCOME_OPTIONS } from "../constants/code-audit.constant.ee";
import type {
  CodeAuditEntryDetailDto,
  CodeAuditEntryRowDto,
  CodeAuditFilterDto,
  CodeAuditOutcome,
} from "../dtos/code-audit.dto.ee";

/** Builds the query string params for listing entries, omitting empty filters. */
export const buildCodeAuditParams = (filter: CodeAuditFilterDto): Record<string, string> => {
  const params: Record<string, string> = {};
  if (filter.userId) params.userId = filter.userId;
  if (filter.conversationId) params.conversationId = filter.conversationId;
  if (filter.from) params.from = filter.from;
  if (filter.to) params.to = filter.to;
  if (filter.outcome) params.outcome = filter.outcome;
  if (filter.page) params.page = String(filter.page);
  if (filter.pageSize) params.pageSize = String(filter.pageSize);
  return params;
};

/** Builds the body for CSV export: the same filters, without paging. */
export const buildCodeAuditExportBody = (filter: CodeAuditFilterDto): CodeAuditFilterDto => {
  const body: CodeAuditFilterDto = {};
  if (filter.userId) body.userId = filter.userId;
  if (filter.conversationId) body.conversationId = filter.conversationId;
  if (filter.from) body.from = filter.from;
  if (filter.to) body.to = filter.to;
  if (filter.outcome) body.outcome = filter.outcome;
  return body;
};

/** Returns the start of the local day as an ISO string, or undefined for an empty date. */
export const dateInputToStartIso = (dateInput: string): string | undefined => {
  if (!dateInput) return undefined;
  const date = new Date(`${dateInput}T00:00:00`);
  if (Number.isNaN(date.getTime())) return undefined;
  return date.toISOString();
};

/** Returns the end of the local day as an ISO string, or undefined for an empty date. */
export const dateInputToEndIso = (dateInput: string): string | undefined => {
  if (!dateInput) return undefined;
  const date = new Date(`${dateInput}T23:59:59.999`);
  if (Number.isNaN(date.getTime())) return undefined;
  return date.toISOString();
};

/** Whether both date inputs are set and the start day is after the end day. */
export const isDateRangeInvalid = (fromDate: string, toDate: string): boolean =>
  Boolean(fromDate && toDate && fromDate > toDate);

/** Returns the display name for the person who ran the code. */
export const getPersonName = (
  row: Pick<
    CodeAuditEntryRowDto | CodeAuditEntryDetailDto,
    "firstName" | "lastName" | "userName" | "userId"
  >,
): string => {
  const fullName = [row.firstName, row.lastName].filter(Boolean).join(" ").trim();
  if (fullName) return fullName;
  if (row.userName) return row.userName;
  return row.userId;
};

/** Names where the code came from: the automation, or else the conversation. */
export const getSourceLabel = (
  row: Pick<
    CodeAuditEntryRowDto | CodeAuditEntryDetailDto,
    "automationName" | "jobId" | "conversationTitle" | "conversationId"
  >,
): string => {
  if (row.jobId) return `Automation: ${row.automationName || row.jobId}`;
  return row.conversationTitle || row.conversationId || "—";
};

/** Returns the human label for a run outcome. */
export const getOutcomeLabel = (outcome: string): string =>
  CODE_AUDIT_OUTCOME_OPTIONS.find((option) => option.value === outcome)?.label ?? outcome;

/** Returns a short duration label. */
export const formatDurationMs = (durationMs?: number | null): string => {
  if (durationMs === null || durationMs === undefined) return "—";
  if (durationMs < 1000) return `${durationMs} ms`;
  return `${(durationMs / 1000).toFixed(1)} s`;
};

/** Returns the CSV file name for the current day. */
export const buildCodeAuditExportFileName = (date: Date = new Date()): string => {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `code-audit-${year}-${month}-${day}.csv`;
};

/** Picks the badge style for a run outcome. */
export const getOutcomeBadgeVariant = (outcome: CodeAuditOutcome) => {
  if (outcome === "success") return "completed" as const;
  if (outcome === "error" || outcome === "oom") return "failed" as const;
  return "review" as const;
};
