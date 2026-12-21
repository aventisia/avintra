import { describe, expect, it } from "vitest";

import { formatCredits } from "../credits-formatter";

describe("formatCredits", () => {
  it("shows large values in full", () => {
    expect(formatCredits(32_114_708)).toBe("32,114,708");
  });

  it("rounds to at most 2 decimals", () => {
    expect(formatCredits(3_211_470.864)).toBe("3,211,470.86");
    expect(formatCredits(286_922.5)).toBe("286,922.5");
    expect(formatCredits(0.1 + 0.2)).toBe("0.3");
  });

  it("shows a small spend against a large balance", () => {
    expect(formatCredits(3_211_470.5)).not.toBe(formatCredits(3_211_465.5));
  });

  it("formats negative values", () => {
    expect(formatCredits(-45_000)).toBe("-45,000");
  });
});
