import { describe, expect, it } from "vitest";

import { formatToolCallLabel, humanizeToolLabel } from "./tool-labels";

describe("formatToolCallLabel", () => {
  it("labels hold_call with exact running, success and failure wording", () => {
    expect(formatToolCallLabel("hold_call", { isRunning: true })).toBe("Putting call on hold…");
    expect(formatToolCallLabel("hold_call", { status: "success" })).toBe("Call is on hold");
    expect(formatToolCallLabel("hold_call")).toBe("Call is on hold");
    expect(formatToolCallLabel("hold_call", { status: "error" })).toBe(
      "Could not put call on hold",
    );
    expect(formatToolCallLabel("hold_call", { isError: true })).toBe("Could not put call on hold");
  });

  it("labels end_call with running, success and failure wording", () => {
    expect(formatToolCallLabel("end_call", { isRunning: true })).toBe("Ending call…");
    expect(formatToolCallLabel("end_call", { status: "success" })).toBe("End call");
    expect(formatToolCallLabel("end_call")).toBe("End call");
    expect(formatToolCallLabel("end_call", { status: "error" })).toBe("Could not end call");
    expect(formatToolCallLabel("end_call", { isError: true })).toBe("Could not end call");
  });

  it("keeps the humanized label for other tools", () => {
    expect(formatToolCallLabel("gmail_send_email", { status: "success" })).toBe(
      "Gmail · Send email",
    );
    expect(formatToolCallLabel("lookup_billing", { isRunning: true })).toBe("Lookup billing");
  });
});

describe("humanizeToolLabel", () => {
  it("falls back to Tool for missing names", () => {
    expect(humanizeToolLabel()).toBe("Tool");
    expect(humanizeToolLabel("")).toBe("Tool");
  });
});
