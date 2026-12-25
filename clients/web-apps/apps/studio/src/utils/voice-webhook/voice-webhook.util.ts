/** Minimum length accepted for an optional transcript webhook signing secret. */
export const VOICE_WEBHOOK_SECRET_MIN_LENGTH = 16;

/** Label for the optional transcript webhook signing secret field. */
export const VOICE_WEBHOOK_SECRET_LABEL = "Signing secret(optional, min 16 chars)";

/** Placeholder for the optional transcript webhook signing secret field. */
export const VOICE_WEBHOOK_SECRET_PLACEHOLDER = "At least 16 characters";

/** Receiver-facing description of the transcript webhook signing contract. */
export const VOICE_WEBHOOK_SECRET_DESCRIPTION =
  "When set, each delivery is HMAC-SHA256 signed. Verify the X-Lyzr-Signature header (t=…,v1=…) by recomputing the digest over `${timestamp}.${rawBody}` with this secret.";

/** Returns the signing secret exactly as entered, or "" when unset. */
export const getVoiceWebhookSecret = (value: unknown): string =>
  typeof value === "string" ? value : "";

/** Whether an optional signing secret is unset, or a plain string of at least 16 characters. */
export const isVoiceWebhookSecretValid = (value: unknown): boolean => {
  if (value === undefined || value === null || value === "") return true;
  return typeof value === "string" && value.length >= VOICE_WEBHOOK_SECRET_MIN_LENGTH;
};

/** Whether the value is an absolute HTTPS webhook URL without userinfo. */
export const isVoiceWebhookHttpsUrl = (value: unknown): boolean => {
  if (typeof value !== "string" || value.trim().length === 0) return false;

  try {
    const url = new URL(value.trim());
    return url.protocol === "https:" && url.username === "" && url.password === "";
  } catch {
    return false;
  }
};
