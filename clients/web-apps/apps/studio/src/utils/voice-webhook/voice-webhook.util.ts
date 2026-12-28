/** Minimum length accepted for an optional transcript webhook signing secret. */
export const VOICE_WEBHOOK_SECRET_MIN_LENGTH = 16;

/** Label for the optional transcript webhook signing secret field. */
export const VOICE_WEBHOOK_SECRET_LABEL = "Signing secret(optional, min 16 chars)";

/** Placeholder for the optional transcript webhook signing secret field. */
export const VOICE_WEBHOOK_SECRET_PLACEHOLDER = "At least 16 characters";

/** Receiver-facing description of the transcript webhook signing contract. */
export const VOICE_WEBHOOK_SECRET_DESCRIPTION =
  "When set, each delivery is HMAC-SHA256 signed. Verify the X-Avintra-Signature header (t=…,v1=…) by recomputing the digest over `${timestamp}.${rawBody}` with this secret.";

/** Shown when a flow still holds a vault reference in place of a plain-text signing secret. */
export const VOICE_WEBHOOK_SECRET_REFERENCE_MESSAGE =
  "The saved vault reference is no longer supported. No webhook is sent until you enter the secret again.";

/** Whether the value is a legacy vault reference rather than a plain-text signing secret. */
export const isVoiceWebhookSecretReference = (value: unknown): boolean =>
  typeof value === "object" && value !== null;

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
