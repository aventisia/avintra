// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { SkillFolderDto } from "../../dtos/skill-folder.dto";
import { SkillTableDto } from "../../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../../enums/component-type.enum";
import {
  buildSkillFolderSummaries,
  canSkillUseFolder,
  filterSkillFolderSummaries,
  getVisibleSkillFolders,
  isSkillUnfiled,
} from "../skill-folder.util";
import { getSkillFolderPath, getSkillListPath } from "../skill-path.util";

const makeFolder = (overrides: Partial<SkillFolderDto> & Pick<SkillFolderDto, "id" | "name">) => ({
  isGlobal: false,
  description: "",
  color: null,
  skillCount: 0,
  ...overrides,
});

const makeSkill = (
  overrides: Partial<SkillTableDto> & Pick<SkillTableDto, "id" | "name">,
): SkillTableDto => ({
  type: ComponentTypeEnum.Custom,
  accessLevel: ResourceAccessTypeEnum.Personal,
  isTenantWideAccess: false,
  isResourceAccessRestricted: false,
  ...overrides,
});

const folders = [
  makeFolder({ id: "global-folder", name: "Global Folder", isGlobal: true }),
  makeFolder({ id: "tenant-folder", name: "Tenant Folder" }),
  makeFolder({ id: "empty-global", name: "Empty Global", isGlobal: true }),
  makeFolder({ id: "empty-tenant", name: "Empty Tenant" }),
];

describe("skill folder summaries", () => {
  it("shows platform folders only on the platform page and keeps empty ones", () => {
    const summaries = buildSkillFolderSummaries(
      folders,
      [
        makeSkill({
          id: "s1",
          name: "s1",
          type: ComponentTypeEnum.Platform,
          isGlobal: true,
          folderId: "global-folder",
        }),
      ],
      "platform",
      true,
      null,
    );

    expect(summaries.map(({ folder }) => folder.id)).toEqual(["empty-global", "global-folder"]);
    expect(summaries.find(({ folder }) => folder.id === "global-folder")?.visibleSkillCount).toBe(
      1,
    );
  });

  it("shows platform and tenant folders on the tenant Tenant tab including empty ones", () => {
    const summaries = buildSkillFolderSummaries(
      folders,
      [
        makeSkill({
          id: "s1",
          name: "s1",
          type: ComponentTypeEnum.Platform,
          isGlobal: false,
          folderId: "tenant-folder",
        }),
      ],
      "tenant",
      true,
      "tenant",
    );

    expect(summaries.map(({ folder }) => folder.id)).toEqual([
      "empty-global",
      "empty-tenant",
      "global-folder",
      "tenant-folder",
    ]);
    expect(summaries.find(({ folder }) => folder.id === "tenant-folder")?.visibleSkillCount).toBe(
      1,
    );
  });

  it("hides empty folders on the tenant Platform tab and only shows global folders", () => {
    const summaries = buildSkillFolderSummaries(
      folders,
      [
        makeSkill({
          id: "s1",
          name: "s1",
          type: ComponentTypeEnum.Platform,
          isGlobal: true,
          folderId: "global-folder",
        }),
      ],
      "tenant",
      true,
      "platform",
    );

    expect(summaries.map(({ folder }) => folder.id)).toEqual(["global-folder"]);
    expect(summaries[0].visibleSkillCount).toBe(1);
  });

  it("combines tenant and platform skills in one folder on the space Library tab and hides empty folders", () => {
    const summaries = buildSkillFolderSummaries(
      folders,
      [
        makeSkill({ id: "tenant-skill", name: "t", folderId: "tenant-folder" }),
        makeSkill({
          id: "platform-skill",
          name: "p",
          type: ComponentTypeEnum.Platform,
          isGlobal: true,
          folderId: "tenant-folder",
        }),
      ],
      "space",
      true,
      "platform",
    );

    expect(summaries.map(({ folder }) => folder.id)).toEqual(["tenant-folder"]);
    expect(summaries[0].visibleSkillCount).toBe(2);
  });

  it("keeps empty folders on the space All tab and counts only skills in visible folders", () => {
    const summaries = buildSkillFolderSummaries(
      folders,
      [
        makeSkill({ id: "s1", name: "s1", folderId: "tenant-folder" }),
        makeSkill({ id: "s2", name: "s2", folderId: "missing-folder" }),
      ],
      "space",
      false,
      "all",
    );

    expect(summaries).toHaveLength(4);
    expect(summaries.find(({ folder }) => folder.id === "tenant-folder")?.visibleSkillCount).toBe(
      1,
    );
  });

  it("filters folders by name or description ignoring case", () => {
    const summaries = buildSkillFolderSummaries(
      [
        makeFolder({ id: "a", name: "Finance", description: "Money skills" }),
        makeFolder({ id: "b", name: "Writing", description: "Drafting help" }),
      ],
      [],
      "space",
      false,
      "all",
    );

    expect(filterSkillFolderSummaries(summaries, "fin").map(({ folder }) => folder.id)).toEqual([
      "a",
    ]);
    expect(filterSkillFolderSummaries(summaries, "DRAFT").map(({ folder }) => folder.id)).toEqual([
      "b",
    ]);
  });

  it("restricts platform folders to platform skills only", () => {
    const globalFolder = folders[0];
    const tenantFolder = folders[1];

    expect(canSkillUseFolder(globalFolder, true)).toBe(true);
    expect(canSkillUseFolder(tenantFolder, true)).toBe(false);
    expect(canSkillUseFolder(tenantFolder, false)).toBe(true);
  });

  it("treats skills whose folder is not visible as unfiled", () => {
    expect(isSkillUnfiled(makeSkill({ id: "a", name: "a" }), new Set(["folder"]))).toBe(true);
    expect(
      isSkillUnfiled(makeSkill({ id: "a", name: "a", folderId: "other" }), new Set(["folder"])),
    ).toBe(true);
    expect(
      isSkillUnfiled(makeSkill({ id: "a", name: "a", folderId: "folder" }), new Set(["folder"])),
    ).toBe(false);
  });

  it("lists visible folders by scope and tab", () => {
    expect(getVisibleSkillFolders(folders, "platform", null).map(({ id }) => id)).toEqual([
      "global-folder",
      "empty-global",
    ]);
    expect(getVisibleSkillFolders(folders, "tenant", "platform").map(({ id }) => id)).toEqual([
      "global-folder",
      "empty-global",
    ]);
    expect(getVisibleSkillFolders(folders, "tenant", "tenant")).toHaveLength(4);
  });
});

describe("skill paths keep the active tab", () => {
  it("keeps the space Library tab and tenant tab on list and folder paths", () => {
    expect(getSkillListPath("space", false, "all")).toBe("/configure/skill-registry");
    expect(getSkillListPath("space", true, "platform")).toBe(
      "/configure/skill-registry?tab=platform",
    );
    expect(getSkillFolderPath("space", "f1", true, "platform")).toBe(
      "/configure/skill-registry/folders/f1?tab=platform",
    );
    expect(getSkillListPath("tenant", true, "platform")).toBe(
      "/tenant/skills-library?tab=platform",
    );
    expect(getSkillFolderPath("tenant", "f1", true, "tenant")).toBe(
      "/tenant/skills-library/folders/f1?tab=tenant",
    );
    expect(getSkillListPath("platform", true, null)).toBe("/sa/skills-library");
    expect(getSkillFolderPath("platform", "f1", true, null)).toBe("/sa/skills-library/folders/f1");
  });
});
