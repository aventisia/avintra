import { isAxiosError } from "axios";

import {
  PUBLISH_RETRY_SAFE_MESSAGE,
  PUBLISH_TIMEOUT_MESSAGE,
  PUBLISH_UNAVAILABLE_MESSAGE,
} from "@/features/react-flow/constants/publish-flow.constant";

const withRetrySafety = (message: string) =>
  /retrying is safe/i.test(message) ? message : `${message} ${PUBLISH_RETRY_SAFE_MESSAGE}`;

export const isPublishTimeoutError = (error: unknown): boolean =>
  isAxiosError(error) && (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT");

// IMPORTANT NOTE: the server can finish after the browser loses the response, so the card must
// verify these failures instead of trusting its "not published" copy.
export const isPublishOutcomeUnknownError = (error: unknown): boolean =>
  isPublishTimeoutError(error) ||
  (isAxiosError(error) && [502, 503, 504].includes(error.response?.status ?? 0));

export const getPublishFailureMessage = (error: unknown): string => {
  if (isAxiosError(error)) {
    if (isPublishTimeoutError(error)) {
      return PUBLISH_TIMEOUT_MESSAGE;
    }

    const status = error.response?.status;
    if (status === 502 || status === 503 || status === 504) {
      return PUBLISH_UNAVAILABLE_MESSAGE;
    }

    const data = error.response?.data;
    // IMPORTANT NOTE: a gateway answers with an HTML page, which must not become publish copy.
    if (typeof data === "string" && data.trim() && !/^\s*</.test(data)) {
      return withRetrySafety(data.trim());
    }
    if (data && typeof data === "object" && "message" in data && typeof data.message === "string") {
      return withRetrySafety(data.message);
    }
    if (error.message.trim()) {
      return withRetrySafety(error.message);
    }

    return PUBLISH_RETRY_SAFE_MESSAGE;
  }

  if (typeof error === "string" && error.trim()) {
    return withRetrySafety(error.trim());
  }
  if (error instanceof Error && error.message.trim()) {
    return withRetrySafety(error.message);
  }

  return PUBLISH_RETRY_SAFE_MESSAGE;
};
