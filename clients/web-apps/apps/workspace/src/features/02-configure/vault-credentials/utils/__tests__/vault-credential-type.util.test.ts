import { describe, expect, it } from "vitest";

import { resolveVaultCredentialType } from "../vault-credential-type.util";

describe("resolveVaultCredentialType", () => {
  it("maps legacy provider names to their vault types", () => {
    expect(resolveVaultCredentialType("M365")).toBe("Outlook");
    expect(resolveVaultCredentialType("Microsoft 365")).toBe("Outlook");
    expect(resolveVaultCredentialType("GoogleWorkspace")).toBe("Gmail");
  });

  it("maps Studio snake-case provider values", () => {
    expect(resolveVaultCredentialType("vertex_ai")).toBe("VertexAi");
  });

  it("returns a canonical option value for any casing", () => {
    expect(resolveVaultCredentialType("openai")).toBe("OpenAI");
    expect(resolveVaultCredentialType("OPENAI")).toBe("OpenAI");
  });

  it("keeps an unknown provider unchanged so the API can decide", () => {
    expect(resolveVaultCredentialType("SomeFutureProvider")).toBe("SomeFutureProvider");
    expect(resolveVaultCredentialType(undefined)).toBeUndefined();
  });
});
