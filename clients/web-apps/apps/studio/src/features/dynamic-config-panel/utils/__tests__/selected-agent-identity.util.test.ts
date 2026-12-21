import { describe, expect, it } from "vitest";

import { isSameSelectedAgent } from "../selected-agent-identity.util";

describe("isSameSelectedAgent", () => {
  const fullDto = {
    id: "version-1",
    flowId: "flow-1",
    name: "Billing agent",
    versionNumber: 3,
    description: "Handles invoices",
  };
  const normalized = {
    id: "version-1",
    flowId: "flow-1",
    name: "Billing agent",
    versionNumber: 3,
  };

  it("matches a normalized form selection with its stored full DTO", () => {
    expect(isSameSelectedAgent(normalized, fullDto)).toBe(true);
  });

  it("compares both flowId and version id", () => {
    expect(isSameSelectedAgent(normalized, { ...fullDto, id: "version-2" })).toBe(false);
    expect(isSameSelectedAgent(normalized, { ...fullDto, flowId: "flow-2" })).toBe(false);
  });

  it("treats missing and cleared selections as the same empty state", () => {
    expect(isSameSelectedAgent(undefined, null)).toBe(true);
    expect(isSameSelectedAgent(null, undefined)).toBe(true);
    expect(isSameSelectedAgent({}, undefined)).toBe(true);
  });

  it("treats a cleared selection as different from a picked agent", () => {
    expect(isSameSelectedAgent(null, fullDto)).toBe(false);
    expect(isSameSelectedAgent(fullDto, null)).toBe(false);
  });
});
