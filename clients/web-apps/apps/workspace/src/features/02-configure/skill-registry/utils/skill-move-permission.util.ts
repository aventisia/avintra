import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { type SkillScope } from "../contexts/skill-scope.context";
import { SkillTableDto } from "../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../enums/component-type.enum";

const CUSTOM_MOVE_ACCESS_LEVELS = new Set<ResourceAccessTypeEnum>([
  ResourceAccessTypeEnum.Personal,
  ResourceAccessTypeEnum.Owner,
  ResourceAccessTypeEnum.Edit,
]);

type CanMoveSkillInScopeInput = {
  skill: SkillTableDto;
  scope: SkillScope;
  activeTab: string | null;
  isLibraryView: boolean;
  isProd: boolean;
  isOM: boolean;
};

/**
 * Whether the current page and access allow moving a skill into or out of a folder:
 * SA moves platform skills on the platform page, TA/OM move tenant skills on the tenant page,
 * and custom skill owners/editors move their skills on Configure → Skills. Prod follows the
 * existing OM-only edit rule.
 */
export const canMoveSkillInScope = ({
  skill,
  scope,
  activeTab,
  isLibraryView,
  isProd,
  isOM,
}: CanMoveSkillInScopeInput) => {
  if (isProd && !isOM) return false;

  if (scope === "platform") {
    return skill.type === ComponentTypeEnum.Platform && skill.isGlobal === true;
  }

  if (scope === "tenant") {
    if (activeTab === "platform") return false;
    return skill.type === ComponentTypeEnum.Platform && skill.isGlobal !== true;
  }

  if (isLibraryView) return false;
  return (
    skill.type !== ComponentTypeEnum.Platform && CUSTOM_MOVE_ACCESS_LEVELS.has(skill.accessLevel)
  );
};
