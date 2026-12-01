import { describe, expect, it } from "vitest";

import { formatTimeOfDay } from "../date-formatter";

describe("formatTimeOfDay", () => {
  it("shows a zero-padded 12-hour clock with seconds", () => {
    expect(formatTimeOfDay(new Date(2026, 11, 1, 7, 0, 1))).toBe("07:00:01 AM");
    expect(formatTimeOfDay(new Date(2026, 11, 1, 12, 0, 0))).toBe("12:00:00 PM");
    expect(formatTimeOfDay(new Date(2026, 11, 1, 0, 0, 0))).toBe("12:00:00 AM");
  });
});
