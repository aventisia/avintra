import { isAxiosError } from "axios";

export type VoiceCatalogErrorKind = "credentials" | "rate_limit" | "unavailable" | "request";

export type VoiceCatalogError = {
  kind: VoiceCatalogErrorKind;
  message: string;
};

const DEFAULT_MESSAGES: Record<VoiceCatalogErrorKind, string> = {
  credentials: "The selected credential is not valid for this provider.",
  rate_limit: "The provider catalog rate limit was reached. Try again later.",
  unavailable: "The provider catalog is unavailable. Try again later.",
  request: "The provider rejected this catalog request.",
};

const CREDENTIAL_DETAIL = /credential|api key|unauthori[sz]ed|forbidden/i;
const RATE_LIMIT_DETAIL = /rate limit/i;

const responseDetail = (data: unknown): string | undefined => {
  if (typeof data === "string") {
    const trimmed = data.trim();
    if (trimmed && !trimmed.startsWith("<")) return trimmed;
    return undefined;
  }
  if (!data || typeof data !== "object") return undefined;
  const record = data as Record<string, unknown>;
  if (typeof record.detail === "string" && record.detail.trim()) {
    return record.detail.trim();
  }
  if (Array.isArray(record.detail)) {
    const first = record.detail.find(
      (entry): entry is { msg?: unknown } =>
        Boolean(entry) && typeof entry === "object" && "msg" in entry,
    );
    if (first && typeof first.msg === "string" && first.msg.trim()) {
      return first.msg.trim();
    }
  }
  if (typeof record.title === "string" && record.title.trim()) return record.title.trim();
  if (typeof record.message === "string" && record.message.trim()) {
    return record.message.trim();
  }
  return undefined;
};

const errorKindFor = (status: number | undefined, detail: string): VoiceCatalogErrorKind => {
  if (status === 429 || (status === undefined && RATE_LIMIT_DETAIL.test(detail))) {
    return "rate_limit";
  }
  if (status === 401 || status === 403) return "credentials";
  if (CREDENTIAL_DETAIL.test(detail)) return "credentials";
  if (status !== undefined && status >= 400 && status < 500) return "request";
  return "unavailable";
};

/** Normalizes a voice-catalog request failure into a user-facing reason and message. */
export const parseVoiceCatalogError = (error: unknown): VoiceCatalogError => {
  let status: number | undefined;
  let detail: string | undefined;

  if (isAxiosError(error)) {
    status = error.response?.status;
    detail = responseDetail(error.response?.data);
  } else if (typeof error === "string") {
    detail = error.trim() || undefined;
  } else if (error && typeof error === "object") {
    const record = error as { response?: { status?: number; data?: unknown } };
    status = record.response?.status;
    detail = responseDetail(record.response?.data);
  }

  const kind = errorKindFor(status, detail ?? "");
  return {
    kind,
    message: detail || DEFAULT_MESSAGES[kind],
  };
};
