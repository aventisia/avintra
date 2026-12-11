export const PUBLISH_TIMEOUT_MS = 2 * 60 * 1000;

// IMPORTANT NOTE: after a lost response the server may still be finishing, so the card checks
// again for a few seconds before it claims the flow was not published.
export const PUBLISH_VERIFY_DELAYS_MS = [2000, 4000, 6000, 8000];
export const PUBLISH_VERIFY_BUDGET_MS = 20 * 1000;
export const PUBLISH_VERIFY_TIMEOUT_MS = 5 * 1000;

export const PUBLISH_TIMEOUT_MESSAGE =
  "Publishing took too long. The flow was not published; retrying is safe.";

export const PUBLISH_UNAVAILABLE_MESSAGE =
  "The server could not finish publishing. The flow was not published; retrying is safe.";

export const PUBLISH_RETRY_SAFE_MESSAGE = "The flow was not published; retrying is safe.";
