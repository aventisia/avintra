import { describe, expect, it } from "vitest";

import { DEFAULT_BRAND_ICON_PATH } from "../brand-icon.constant";

const publicFiles = new Set(
  Object.keys(import.meta.glob(["/public/brand-img/*"])).map((file) =>
    file.replace(/^\/public/, ""),
  ),
);

describe("brand icon default fallback", () => {
  it("ships the default fallback icon", () => {
    expect(publicFiles.has(DEFAULT_BRAND_ICON_PATH)).toBe(true);
  });
});
