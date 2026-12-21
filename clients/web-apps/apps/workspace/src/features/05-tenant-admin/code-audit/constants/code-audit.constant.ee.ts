export const CODE_AUDIT_QUERY_KEY = ["code-audit"] as const;

export const CODE_AUDIT_PAGE_SIZE = 25;

export const CODE_AUDIT_DEFAULT_RETENTION_DAYS = 90;
export const CODE_AUDIT_MIN_RETENTION_DAYS = 1;
export const CODE_AUDIT_MAX_RETENTION_DAYS = 3650;

export const CODE_AUDIT_OUTCOME_OPTIONS = [
  { value: "success", label: "Success" },
  { value: "error", label: "Error" },
  { value: "timeout", label: "Timeout" },
  { value: "oom", label: "Out of memory" },
  { value: "output_limit", label: "Output limit" },
] as const;
