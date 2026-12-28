import { describe, expect, it } from "vitest";

import {
  VOICE_WEBHOOK_SECRET_DESCRIPTION,
  VOICE_WEBHOOK_SECRET_LABEL,
  VOICE_WEBHOOK_SECRET_PLACEHOLDER,
  isVoiceWebhookHttpsUrl,
  isVoiceWebhookSecretReference,
  isVoiceWebhookSecretValid,
} from "../voice-webhook.util";

describe("voice webhook helpers", () => {
  it("tells a legacy vault reference apart from a plain-text secret", () => {
    expect(isVoiceWebhookSecretReference({ credential_name: "Billing signer" })).toBe(true);
    expect(isVoiceWebhookSecretReference("super-secret-value")).toBe(false);
    expect(isVoiceWebhookSecretReference("")).toBe(false);
    expect(isVoiceWebhookSecretReference(null)).toBe(false);
  });

  it("accepts empty or 16+ character secrets", () => {
    expect(isVoiceWebhookSecretValid("")).toBe(true);
    expect(isVoiceWebhookSecretValid(undefined)).toBe(true);
    expect(isVoiceWebhookSecretValid(null)).toBe(true);
    expect(isVoiceWebhookSecretValid("   ")).toBe(false);
    expect(isVoiceWebhookSecretValid("123456789012345")).toBe(false);
    expect(isVoiceWebhookSecretValid("1234567890123456")).toBe(true);
  });

  it("rejects legacy credential-reference objects as signing secrets", () => {
    expect(isVoiceWebhookSecretValid({ credential_name: "Billing signer" })).toBe(false);
    expect(isVoiceWebhookSecretValid(true)).toBe(false);
    expect(isVoiceWebhookSecretValid(1234567890123456)).toBe(false);
  });

  it("accepts only absolute HTTPS URLs without userinfo", () => {
    expect(isVoiceWebhookHttpsUrl("https://example.com/hook")).toBe(true);
    expect(isVoiceWebhookHttpsUrl(" https://example.com/hook ")).toBe(true);
    expect(isVoiceWebhookHttpsUrl("http://example.com/hook")).toBe(false);
    expect(isVoiceWebhookHttpsUrl("https://user:pass@example.com/hook")).toBe(false);
    expect(isVoiceWebhookHttpsUrl("https://user@example.com/hook")).toBe(false);
    expect(isVoiceWebhookHttpsUrl("/hook")).toBe(false);
    expect(isVoiceWebhookHttpsUrl("")).toBe(false);
  });

  it("keeps the requested signing secret copy", () => {
    expect(VOICE_WEBHOOK_SECRET_LABEL).toBe("Signing secret(optional, min 16 chars)");
    expect(VOICE_WEBHOOK_SECRET_PLACEHOLDER).toBe("At least 16 characters");
    expect(VOICE_WEBHOOK_SECRET_DESCRIPTION).toBe(
      "When set, each delivery is HMAC-SHA256 signed. Verify the X-Avintra-Signature header (t=…,v1=…) by recomputing the digest over `${timestamp}.${rawBody}` with this secret.",
    );
  });
});
