import { DatabaseOptionsEnum } from "@avplatform/ui/enums/database-options-enum";
import { describe, expect, it, vi } from "vitest";

// IMPORTANT NOTE: the schema imports @avplatform/ui/utils, whose barrel reads `window`
// at load time, so the stub must exist before the dynamic import runs.
vi.stubGlobal("window", {});

const { tenantZodSchema } = await import("../tenant-zod-schema.constant.ee");
const { buildTenantRequestPayload } = await import("../../utils/tenant-payload.util.ee");

const emptyUser = { firstName: "", lastName: "", email: "" };

const validTenant = {
  id: "",
  name: "Acme",
  domain: "example.com",
  supportUser: emptyUser,
  clientFirstUser: emptyUser,
  type: "Organization",
  resourceType: "Shared",
  currency: "USD",
  effectiveDate: new Date("2027-01-01T00:00:00Z"),
  renewalDate: new Date("2027-01-01T00:00:00Z"),
  isTwoFAEnabled: false,
  isChangeRequestEnabled: false,
  isPwdEnabled: true,
  isSSOEnabled: false,
  isPwdNeverExpiresEnabled: true,
  daysBeforePwdExpires: "730",
  isIdleSessionTimeoutEnabled: true,
  idleSessionTimeoutMinutes: "10",
  isDisabled: false,
  dbOption: DatabaseOptionsEnum.Shared,
  createdBy: "Admin",
  createdOn: new Date("2026-01-01T00:00:00Z"),
  lastModifiedBy: "Admin",
  lastModifiedOn: new Date("2026-01-01T00:00:00Z"),
};

const parseTenant = (overrides: Partial<typeof validTenant> = {}) =>
  tenantZodSchema.safeParse({ ...validTenant, ...overrides });

const issueMessages = (result: ReturnType<typeof parseTenant>, path?: string[]) =>
  result.success
    ? []
    : result.error.issues
        .filter((issue) => !path || issue.path.join(".") === path.join("."))
        .map((issue) => issue.message);

describe("tenantZodSchema provisioning users", () => {
  it("accepts empty provisioning user groups", () => {
    expect(parseTenant().success).toBe(true);
  });

  it("accepts a whitespace-only provisioning user group", () => {
    expect(
      parseTenant({
        supportUser: { firstName: "   ", lastName: "\t", email: "  " },
      }).success,
    ).toBe(true);
  });

  it("rejects a partial provisioning user group", () => {
    const result = parseTenant({
      supportUser: { firstName: "Support", lastName: "", email: "" },
    });

    expect(result.success).toBe(false);
    expect(issueMessages(result, ["supportUser", "lastName"])).toContain("Last name is required");
    expect(issueMessages(result, ["supportUser", "email"])).toContain("Email is required");
  });

  it.each(["John_Doe", "John\tDoe"])("rejects invalid provisioning name %j", (firstName) => {
    const result = parseTenant({
      supportUser: { firstName, lastName: "Doe", email: "support@example.com" },
    });

    expect(result.success).toBe(false);
    expect(issueMessages(result, ["supportUser", "firstName"])).toContain(
      "First name can only contain letters and a single space between words",
    );
  });

  it("validates provisioning names and emails after trimming", () => {
    expect(
      parseTenant({
        supportUser: {
          firstName: " Support ",
          lastName: " Agent ",
          email: " support@example.com ",
        },
        clientFirstUser: {
          firstName: "Client",
          lastName: "Admin",
          email: " client@example.com ",
        },
      }).success,
    ).toBe(true);
  });

  it("rejects the same email for both provisioning users ignoring case and spaces", () => {
    const result = parseTenant({
      supportUser: { firstName: "Support", lastName: "Agent", email: "Support@Example.com" },
      clientFirstUser: { firstName: "Client", lastName: "Admin", email: " support@example.com " },
    });

    expect(result.success).toBe(false);
    expect(issueMessages(result, ["clientFirstUser", "email"])).toContain(
      "Client first user email must be different from the support user email",
    );
  });

  it("keeps max length checks on untrimmed values", () => {
    const result = parseTenant({
      supportUser: {
        firstName: "a".repeat(50) + " ",
        lastName: "Agent",
        email: "support@example.com",
      },
    });

    expect(result.success).toBe(false);
    expect(issueMessages(result, ["supportUser", "firstName"])).toContain(
      "First name must not exceed 50 characters",
    );
  });

  it("requires a resource type", () => {
    const result = parseTenant({ resourceType: "" });

    expect(result.success).toBe(false);
    expect(issueMessages(result, ["resourceType"])).toContain("Resource type is required");
  });
});

describe("buildTenantRequestPayload", () => {
  const parseValidTenant = (overrides: Partial<typeof validTenant> = {}) =>
    tenantZodSchema.parse({ ...validTenant, ...overrides });

  it("omits empty provisioning user groups on create", () => {
    const payload = buildTenantRequestPayload(
      parseValidTenant({
        supportUser: { firstName: " ", lastName: "", email: "" },
        clientFirstUser: { firstName: "", lastName: "", email: "" },
      }),
      "create",
      "admin@example.com",
    );

    expect(payload).not.toHaveProperty("supportUser");
    expect(payload).not.toHaveProperty("clientFirstUser");
    expect(payload.lastModifiedBy).toBe("admin@example.com");
    expect(payload.lastModifiedOn).toEqual(expect.any(String));
  });

  it("keeps filled provisioning users on create and drops empty ones", () => {
    const supportUser = { firstName: "Support", lastName: "Agent", email: "support@example.com" };
    const payload = buildTenantRequestPayload(
      parseValidTenant({
        supportUser,
        clientFirstUser: { firstName: "", lastName: "", email: "" },
      }),
      "create",
      "admin@example.com",
    );

    expect(payload.supportUser).toEqual(supportUser);
    expect(payload).not.toHaveProperty("clientFirstUser");
  });

  it("strips provisioning users on update", () => {
    const payload = buildTenantRequestPayload(
      parseValidTenant({
        supportUser: { firstName: "Support", lastName: "Agent", email: "support@example.com" },
        clientFirstUser: { firstName: "Client", lastName: "Admin", email: "client@example.com" },
      }),
      "update",
      "admin@example.com",
    );

    expect(payload).not.toHaveProperty("supportUser");
    expect(payload).not.toHaveProperty("clientFirstUser");
  });

  it("sends the tenant type and chosen resource type", () => {
    const payload = buildTenantRequestPayload(
      parseValidTenant({ type: "Unspecified", resourceType: "OnPrem" }),
      "update",
      "admin@example.com",
    );

    expect(payload.type).toBe("Unspecified");
    expect(payload.resourceType).toBe("OnPrem");
  });
});
