// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { DATA_QUERY_KEY } from "../../constants";
import {
  getSkillFoldersQueryKey,
  getSkillLibraryQueryKey,
  getSkillListQueryKey,
} from "../skill-query.util";

describe("skill query keys", () => {
  it("keeps the All-tab list key distinct from the space library key", () => {
    const listKey = getSkillListQueryKey("space-1", "dev");
    const libraryKey = getSkillLibraryQueryKey("space", "space-1", "dev");

    expect(listKey).toEqual([...DATA_QUERY_KEY, "space-1", "dev"]);
    expect(libraryKey).toEqual([...DATA_QUERY_KEY, "PLATFORM", "space", "space-1", "dev"]);
    expect(listKey).not.toEqual(libraryKey);
  });

  it("separates library keys by scope", () => {
    const spaceKey = getSkillLibraryQueryKey("space", "space-1", "dev");
    const tenantKey = getSkillLibraryQueryKey("tenant", "space-1", "dev");
    const platformKey = getSkillLibraryQueryKey("platform", "space-1", "dev");

    expect(spaceKey).not.toEqual(tenantKey);
    expect(tenantKey).not.toEqual(platformKey);
    expect(spaceKey).not.toEqual(platformKey);
  });

  it("keeps the folders key distinct and under the skill invalidation prefix", () => {
    const foldersKey = getSkillFoldersQueryKey();

    expect(foldersKey).toEqual([...DATA_QUERY_KEY, "folders"]);
    expect(foldersKey).not.toEqual(getSkillListQueryKey("space-1", "dev"));
  });
});
