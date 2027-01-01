/** The outcome of one sandbox run. */
export type CodeAuditOutcome = "success" | "error" | "timeout" | "oom" | "output_limit";

/** Filters for the code audit trail. */
export interface CodeAuditFilterDto {
  userId?: string;
  conversationId?: string;
  from?: string;
  to?: string;
  outcome?: string;
  page?: number;
  pageSize?: number;
}

/** One code sandbox run in the workspace's audit trail list. */
export interface CodeAuditEntryRowDto {
  id: string;
  timestamp: string;
  userId: string;
  userName?: string | null;
  firstName?: string | null;
  lastName?: string | null;
  conversationId?: string | null;
  conversationTitle?: string | null;
  /** The automation run that asked for the code; absent for chat code. */
  jobId?: string | null;
  automationName?: string | null;
  outcome: CodeAuditOutcome;
  exitCode?: number | null;
  timedOut: boolean;
  oomKilled: boolean;
  outputLimitHit: boolean;
  durationMs?: number | null;
  filesCount: number;
  codeTruncated: boolean;
  error?: string | null;
}

/** A page of code audit trail entries, newest first. */
export interface CodeAuditEntryPageDto {
  items: CodeAuditEntryRowDto[];
  totalCount: number;
  page: number;
  pageSize: number;
}

/** One code audit entry with the redacted code. */
export interface CodeAuditEntryDetailDto {
  id: string;
  timestamp: string;
  userId: string;
  userName?: string | null;
  firstName?: string | null;
  lastName?: string | null;
  conversationId?: string | null;
  conversationTitle?: string | null;
  /** The automation run that asked for the code; absent for chat code. */
  jobId?: string | null;
  automationName?: string | null;
  sandboxId?: string | null;
  codeSha256: string;
  code: string;
  codeTruncated: boolean;
  outcome: CodeAuditOutcome;
  exitCode?: number | null;
  timedOut: boolean;
  oomKilled: boolean;
  outputLimitHit: boolean;
  durationMs?: number | null;
  workspaceReset: boolean;
  error?: string | null;
  files: string[];
  /** Names of the inputs an automation step passed in; their values are never recorded. */
  inputNames: string[];
}

/** A conversation that has code audit entries, for the conversation filter. */
export interface CodeAuditConversationOptionDto {
  conversationId: string;
  title?: string | null;
}

/** The workspace's code audit retention period in days. */
export interface CodeAuditRetentionDto {
  retentionDays: number;
}
