import { describe, expect, it } from "vitest";

import { toSuggestedActionStarters } from "../chat-starters.util";

describe("toSuggestedActionStarters", () => {
  it("returns no group without usable actions", () => {
    expect(toSuggestedActionStarters(undefined)).toEqual([]);
    expect(toSuggestedActionStarters(["  ", null])).toEqual([]);
  });

  it("trims and de-duplicates actions into one group", () => {
    const [group] = toSuggestedActionStarters([" Summarise ", "Summarise", "Translate"]);
    expect(group.prompts).toEqual(["Summarise", "Translate"]);
  });
});
