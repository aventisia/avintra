import { describe, expect, it } from "vitest";

import { toScheduleFormValues } from "../schedule-prefill.util";

describe("toScheduleFormValues", () => {
  it("fills a weekday morning schedule", () => {
    expect(
      toScheduleFormValues({
        frequency: "Weekly",
        atTime: "08:00",
        weekdays: [1, 2, 3, 4, 5],
        timezone: "Asia/Kolkata",
      }),
    ).toMatchObject({
      frequency: "Weekly",
      atTime: "08:00",
      interval: "1",
      weekdays: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
      timezone: "Asia/Kolkata",
    });
  });

  it("ignores days that are not a list", () => {
    expect(toScheduleFormValues({ weekdays: "1,2" as unknown as number[] }).weekdays).toEqual([]);
  });

  it("drops what the form cannot hold", () => {
    expect(
      toScheduleFormValues({
        frequency: "Yearly",
        atTime: "8am",
        interval: -1,
        weekdays: [0, 8],
        monthDays: [1, 40],
        timezone: "Mars/Olympus",
      }),
    ).toMatchObject({
      frequency: "Daily",
      atTime: "00:00",
      interval: "1",
      weekdays: [],
      monthDays: ["1"],
    });
  });
});
