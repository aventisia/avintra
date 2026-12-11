import { describe, expect, it } from "vitest";

import {
  formatWidgetOrigins,
  normalizeWidgetOrigin,
  normalizeWidgetOrigins,
  parseWidgetOrigins,
} from "../api-key-widget-scope.util";

describe("normalizeWidgetOrigin", () => {
  it("returns the lowercase bare origin", () => {
    expect(normalizeWidgetOrigin(" HTTPS://Shop.Example.COM ")).toBe("https://shop.example.com");
    expect(normalizeWidgetOrigin("http://localhost:3000")).toBe("http://localhost:3000");
  });

  it("rejects values that are not a bare http origin", () => {
    for (const value of [
      "",
      "shop.example.com",
      "ftp://shop.example.com",
      "https://shop.example.com/checkout",
      "https://shop.example.com?ref=1",
      "https://shop.example.com#top",
      "https://user:secret@shop.example.com",
    ])
      expect(normalizeWidgetOrigin(value), value).toBeNull();
  });
});

describe("parseWidgetOrigins", () => {
  it("splits the textarea into trimmed non-empty lines", () => {
    expect(parseWidgetOrigins(" https://a.example \r\n\r\nhttps://b.example\n")).toEqual([
      "https://a.example",
      "https://b.example",
    ]);
  });

  it("round-trips through the stored origin list", () => {
    const origins = ["https://a.example", "https://b.example"];

    expect(parseWidgetOrigins(formatWidgetOrigins(origins))).toEqual(origins);
  });
});

describe("normalizeWidgetOrigins", () => {
  it("normalizes, deduplicates, and preserves order", () => {
    expect(
      normalizeWidgetOrigins(["HTTPS://A.Example", "https://a.example", "http://b.example"]),
    ).toEqual(["https://a.example", "http://b.example"]);
  });

  it("rejects the whole list when one entry is not a bare origin", () => {
    expect(normalizeWidgetOrigins(["https://a.example", "https://a.example/path"])).toBeNull();
  });
});
