import { describe, expect, it } from "vitest";

import { getM365AgentTool } from "../m365-agent-tool.util";

describe("getM365AgentTool", () => {
  it("accepts only fixed mailbox addresses for Outlook", () => {
    const outlook = getM365AgentTool("avintra_m365_outlook")!;

    expect(outlook.isAddress("info@contoso.com")).toBe(true);
    for (const value of ["info", "{{input}}@contoso.com", "a@contoso.com/x", "a b@contoso.com"]) {
      expect(outlook.isAddress(value)).toBe(false);
    }
  });

  it("accepts only https site addresses for SharePoint", () => {
    const sharePoint = getM365AgentTool("avintra_m365_sharepoint")!;

    expect(sharePoint.isAddress("https://contoso.sharepoint.com/sites/Sales")).toBe(true);
    for (const value of [
      "contoso.sharepoint.com",
      "http://contoso.sharepoint.com",
      "https://contoso.sharepoint.com/sites/{{name}}",
      "https://contoso.sharepoint.com/?x=1",
    ]) {
      expect(sharePoint.isAddress(value)).toBe(false);
    }
  });

  it("is undefined for other tools", () => {
    expect(getM365AgentTool("avintra_queues")).toBeUndefined();
  });
});
