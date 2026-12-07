import axios from "axios";

const FALLBACK_MESSAGE = "Failed to load models.";

/**
 * Returns the pipeline's `detail` message for a failed model list request, or a generic message.
 */
export const toLoadModelsErrorMessage = (error: unknown): string => {
  if (!axios.isAxiosError(error)) return FALLBACK_MESSAGE;
  const detail: unknown = error.response?.data?.detail;
  return typeof detail === "string" && detail.trim() ? detail : FALLBACK_MESSAGE;
};
