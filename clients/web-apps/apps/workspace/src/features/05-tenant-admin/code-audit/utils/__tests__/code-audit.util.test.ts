// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import {
  buildCodeAuditExportBody,
  buildCodeAuditExportFileName,
  buildCodeAuditParams,
  dateInputToEndIso,
  dateInputToStartIso,
  formatDurationMs,
  getOutcomeLabel,
  getPersonName,
  getSourceLabel,
  isDateRangeInvalid,
} from "../code-audit.util.ee";

describe("buildCodeAuditParams", () => {
  it("keeps only the filters that are set", () => {
    expect(
      buildCodeAuditParams({
        userId: "u1",
        conversationId: "c1",
        from: "2026-01-01T00:00:00.000Z",
        to: "2026-01-02T00:00:00.000Z",
        outcome: "error",
        page: 2,
        pageSize: 25,
      }),
    ).toEqual({
      userId: "u1",
      conversationId: "c1",
      from: "2026-01-01T00:00:00.000Z",
      to: "2026-01-02T00:00:00.000Z",
      outcome: "error",
      page: "2",
      pageSize: "25",
    });

    expect(buildCodeAuditParams({})).toEqual({});
  });
});

describe("buildCodeAuditExportBody", () => {
  it("keeps filters and drops paging", () => {
    expect(
      buildCodeAuditExportBody({
        userId: "u1",
        outcome: "timeout",
        page: 3,
        pageSize: 100,
      }),
    ).toEqual({ userId: "u1", outcome: "timeout" });
  });
});

describe("date input conversion", () => {
  it("covers the whole local day", () => {
    const from = new Date(dateInputToStartIso("2026-03-10")!);
    const to = new Date(dateInputToEndIso("2026-03-10")!);

    expect(from.getFullYear()).toBe(2026);
    expect(from.getMonth()).toBe(2);
    expect(from.getDate()).toBe(10);
    expect(from.getHours()).toBe(0);
    expect(from.getMinutes()).toBe(0);
    expect(to.getDate()).toBe(10);
    expect(to.getHours()).toBe(23);
    expect(to.getMinutes()).toBe(59);
    expect(to.getSeconds()).toBe(59);
  });

  it("returns undefined for an empty date", () => {
    expect(dateInputToStartIso("")).toBeUndefined();
    expect(dateInputToEndIso("")).toBeUndefined();
  });

  it("flags a reversed date range", () => {
    expect(isDateRangeInvalid("2026-03-11", "2026-03-10")).toBe(true);
    expect(isDateRangeInvalid("2026-03-10", "2026-03-10")).toBe(false);
    expect(isDateRangeInvalid("", "2026-03-10")).toBe(false);
  });
});

describe("display helpers", () => {
  it("prefers the full name, then user name, then id", () => {
    expect(
      getPersonName({ firstName: "Ada", lastName: "Lovelace", userName: "ada", userId: "u1" }),
    ).toBe("Ada Lovelace");
    expect(getPersonName({ firstName: "", lastName: null, userName: "ada", userId: "u1" })).toBe(
      "ada",
    );
    expect(getPersonName({ firstName: null, lastName: null, userName: null, userId: "u1" })).toBe(
      "u1",
    );
  });

  it("labels outcomes", () => {
    expect(getOutcomeLabel("output_limit")).toBe("Output limit");
    expect(getOutcomeLabel("oom")).toBe("Out of memory");
    expect(getOutcomeLabel("other")).toBe("other");
  });

  it("formats durations", () => {
    expect(formatDurationMs(null)).toBe("—");
    expect(formatDurationMs(250)).toBe("250 ms");
    expect(formatDurationMs(1500)).toBe("1.5 s");
  });

  it("builds a dated CSV file name", () => {
    expect(buildCodeAuditExportFileName(new Date(2026, 2, 9))).toBe("code-audit-2026-03-09.csv");
  });
});

describe("getSourceLabel", () => {
  it("names the automation, else the conversation", () => {
    expect(getSourceLabel({ jobId: "j1", automationName: "Month end" })).toBe(
      "Automation: Month end",
    );
    expect(getSourceLabel({ conversationId: "c1", conversationTitle: "Sales" })).toBe("Sales");
    expect(getSourceLabel({})).toBe("—");
  });
});
