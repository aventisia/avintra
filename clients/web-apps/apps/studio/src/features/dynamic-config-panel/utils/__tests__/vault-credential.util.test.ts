import { describe, expect, it } from "vitest";

import {
  getVaultCredentialBrandIcon,
  isApplicationAccessField,
  resolveVaultCredentialType,
} from "../vault-credential.util";

describe("resolveVaultCredentialType", () => {
  it("maps a service-specific M365 connector to its vault type", () => {
    expect(resolveVaultCredentialType("M365", "microsoft365/Outlook/mail")).toBe("Outlook");
    expect(resolveVaultCredentialType("M365", "microsoft365/SharePoint/files")).toBe("Sharepoint");
  });

  it("falls back to Excel for the generic M365 connector", () => {
    expect(resolveVaultCredentialType("M365", "microsoft365/files")).toBe("Excel");
    expect(resolveVaultCredentialType("M365")).toBe("Excel");
  });

  it("keeps every other type as the field names it", () => {
    expect(resolveVaultCredentialType("OpenAI")).toBe("OpenAI");
    expect(resolveVaultCredentialType(undefined)).toBeUndefined();
  });
});

describe("isApplicationAccessField", () => {
  it("is true only for in-house Microsoft 365 connector fields", () => {
    expect(isApplicationAccessField("M365")).toBe(true);
    expect(isApplicationAccessField("Outlook")).toBe(false);
    expect(isApplicationAccessField(undefined)).toBe(false);
  });
});

describe("getVaultCredentialBrandIcon", () => {
  it("resolves model providers and in-house connectors", () => {
    expect(getVaultCredentialBrandIcon("OpenAI")).toBe("/brand-img/openai.svg");
    expect(getVaultCredentialBrandIcon("Outlook")).toBe("/assets/Outlook.svg");
    expect(getVaultCredentialBrandIcon("xai")).toBe("/brand-img/xai.svg");
  });

  it("returns nothing for an unknown type", () => {
    expect(getVaultCredentialBrandIcon("Unknown")).toBeUndefined();
    expect(getVaultCredentialBrandIcon(undefined)).toBeUndefined();
  });
});
