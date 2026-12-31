import { describe, expect, it } from "vitest";

import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { SkillTableDto } from "../../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../../enums/component-type.enum";
import { canMoveSkillInScope } from "../skill-move-permission.util";

const makeSkill = (
  overrides: Partial<SkillTableDto> & Pick<SkillTableDto, "type" | "accessLevel">,
): SkillTableDto => ({
  name: "skill",
  isTenantWideAccess: false,
  isResourceAccessRestricted: false,
  ...overrides,
});

const base = {
  scope: "space" as const,
  activeTab: "all" as string | null,
  isLibraryView: false,
  isProd: false,
  isOM: false,
};

describe("canMoveSkillInScope", () => {
  const globalPlatformSkill = makeSkill({
    type: ComponentTypeEnum.Platform,
    accessLevel: ResourceAccessTypeEnum.View,
    isGlobal: true,
  });
  const tenantPlatformSkill = makeSkill({
    type: ComponentTypeEnum.Platform,
    accessLevel: ResourceAccessTypeEnum.View,
    isGlobal: false,
  });
  const personalSkill = makeSkill({
    type: ComponentTypeEnum.Custom,
    accessLevel: ResourceAccessTypeEnum.Personal,
  });

  it("allows a super admin to move global platform skills on the platform page", () => {
    expect(
      canMoveSkillInScope({
        ...base,
        skill: globalPlatformSkill,
        scope: "platform",
        activeTab: null,
      }),
    ).toBe(true);
    expect(
      canMoveSkillInScope({
        ...base,
        skill: tenantPlatformSkill,
        scope: "platform",
        activeTab: null,
      }),
    ).toBe(false);
  });

  it("allows a tenant admin or orchestration manager to move tenant skills on the Tenant tab", () => {
    expect(
      canMoveSkillInScope({
        ...base,
        skill: tenantPlatformSkill,
        scope: "tenant",
        activeTab: "tenant",
      }),
    ).toBe(true);
    expect(
      canMoveSkillInScope({
        ...base,
        skill: globalPlatformSkill,
        scope: "tenant",
        activeTab: "tenant",
      }),
    ).toBe(false);
    expect(
      canMoveSkillInScope({
        ...base,
        skill: tenantPlatformSkill,
        scope: "tenant",
        activeTab: "platform",
      }),
    ).toBe(false);
  });

  it("allows custom owners and editors to move their skills but not viewers or library rows", () => {
    expect(canMoveSkillInScope({ ...base, skill: personalSkill })).toBe(true);
    expect(
      canMoveSkillInScope({
        ...base,
        skill: makeSkill({
          type: ComponentTypeEnum.Custom,
          accessLevel: ResourceAccessTypeEnum.Owner,
        }),
      }),
    ).toBe(true);
    expect(
      canMoveSkillInScope({
        ...base,
        skill: makeSkill({
          type: ComponentTypeEnum.Custom,
          accessLevel: ResourceAccessTypeEnum.Edit,
        }),
      }),
    ).toBe(true);
    expect(
      canMoveSkillInScope({
        ...base,
        skill: makeSkill({
          type: ComponentTypeEnum.Custom,
          accessLevel: ResourceAccessTypeEnum.View,
        }),
      }),
    ).toBe(false);
    expect(canMoveSkillInScope({ ...base, skill: personalSkill, isLibraryView: true })).toBe(false);
    expect(canMoveSkillInScope({ ...base, skill: tenantPlatformSkill })).toBe(false);
  });

  it("requires the orchestration manager role in Prod", () => {
    expect(canMoveSkillInScope({ ...base, skill: personalSkill, isProd: true })).toBe(false);
    expect(canMoveSkillInScope({ ...base, skill: personalSkill, isProd: true, isOM: true })).toBe(
      true,
    );
    expect(
      canMoveSkillInScope({
        ...base,
        skill: globalPlatformSkill,
        scope: "platform",
        activeTab: null,
        isProd: true,
      }),
    ).toBe(false);
  });
});
