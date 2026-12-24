import { describe, expect, it } from "vitest";

import type { FlowVersionHistoryDto } from "../../dtos/agent-history-dto";
import { groupSettingsHistoryByDay } from "../settings-history.util";

const history = (overrides: Partial<FlowVersionHistoryDto>): FlowVersionHistoryDto => ({
  id: "id",
  flowVersionId: "version",
  versionNumber: 1,
  flowId: "flow",
  flowName: "Agent",
  createdOn: "2026-11-10T10:00:00+00:00",
  lastModifiedOn: "2026-11-10T10:00:00+00:00",
  ...overrides,
});

describe("groupSettingsHistoryByDay", () => {
  it("orders newest first and numbers entries oldest = 1", () => {
    const sections = groupSettingsHistoryByDay([
      history({ id: "oldest", lastModifiedOn: "2026-11-10T10:00:00+00:00" }),
      history({ id: "newest", lastModifiedOn: "2026-11-12T10:00:00+00:00" }),
      history({ id: "middle", lastModifiedOn: "2026-11-11T10:00:00+00:00" }),
    ]);

    const entries = sections.flatMap((section) => section.entries);
    expect(entries.map((entry) => [entry.id, entry.number])).toEqual([
      ["newest", 3],
      ["middle", 2],
      ["oldest", 1],
    ]);
  });

  it("sorts by last modification when present and falls back to creation time", () => {
    const sections = groupSettingsHistoryByDay([
      history({
        id: "created-later",
        createdOn: "2026-11-15T10:00:00+00:00",
        lastModifiedOn: "2026-11-16T08:00:00+00:00",
      }),
      history({
        id: "edited-later",
        createdOn: "2026-11-10T10:00:00+00:00",
        lastModifiedOn: "2026-11-16T09:00:00+00:00",
      }),
      history({
        id: "never-edited",
        createdOn: "2026-11-17T10:00:00+00:00",
        lastModifiedOn: undefined,
      }),
    ]);

    expect(sections.flatMap((section) => section.entries.map((entry) => entry.id))).toEqual([
      "never-edited",
      "edited-later",
      "created-later",
    ]);
  });

  it("groups entries saved on the same day while keeping numbers global", () => {
    const dayOneMorning = new Date(2026, 10, 10, 9, 0).toISOString();
    const dayOneEvening = new Date(2026, 10, 10, 18, 0).toISOString();
    const dayTwo = new Date(2026, 10, 11, 12, 0).toISOString();
    const sections = groupSettingsHistoryByDay([
      history({ id: "one-morning", createdOn: dayOneMorning, lastModifiedOn: undefined }),
      history({ id: "one-evening", createdOn: dayOneEvening, lastModifiedOn: undefined }),
      history({ id: "two", createdOn: dayTwo, lastModifiedOn: undefined }),
    ]);

    expect(sections).toHaveLength(2);
    expect(sections[0].entries.map((entry) => [entry.id, entry.number])).toEqual([["two", 3]]);
    expect(sections[1].entries.map((entry) => [entry.id, entry.number])).toEqual([
      ["one-evening", 2],
      ["one-morning", 1],
    ]);
  });

  it("keeps entries with unparseable dates as an unknown-date group", () => {
    const sections = groupSettingsHistoryByDay([
      history({ id: "bad", createdOn: "not-a-date", lastModifiedOn: undefined }),
    ]);

    expect(sections).toHaveLength(1);
    expect(sections[0].entries[0]).toMatchObject({
      id: "bad",
      number: 1,
      dateLabel: "Unknown date",
      timeLabel: "-",
    });
  });

  it("returns no groups for an empty or missing list", () => {
    expect(groupSettingsHistoryByDay([])).toEqual([]);
    expect(groupSettingsHistoryByDay(undefined)).toEqual([]);
  });
});
