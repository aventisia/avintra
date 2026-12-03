import { describe, expect, it } from "vitest";

import {
  DARK_ICON_VARIANT_PATHS,
  DEFAULT_BRAND_ICON_PATH,
  INVERT_IN_DARK_ICON_PATHS,
} from "../brand-icon.constant";

const publicFiles = new Set(
  Object.keys(import.meta.glob(["/public/brand-img/*", "/public/assets/Database.svg"])).map(
    (file) => file.replace(/^\/public/, ""),
  ),
);

describe("brand icon dark mode paths", () => {
  it("points every inverted icon at a file in public", () => {
    const missing = [...INVERT_IN_DARK_ICON_PATHS].filter((path) => !publicFiles.has(path));
    expect(missing).toEqual([]);
  });

  it("points every dark variant and its light icon at a file in public", () => {
    const missing = Object.entries(DARK_ICON_VARIANT_PATHS)
      .flat()
      .filter((path) => !publicFiles.has(path));
    expect(missing).toEqual([]);
  });

  it("never both inverts an icon and gives it a dark variant", () => {
    const both = Object.keys(DARK_ICON_VARIANT_PATHS).filter((path) =>
      INVERT_IN_DARK_ICON_PATHS.has(path),
    );
    expect(both).toEqual([]);
  });

  it("ships the default fallback icon", () => {
    expect(publicFiles.has(DEFAULT_BRAND_ICON_PATH)).toBe(true);
  });
});
