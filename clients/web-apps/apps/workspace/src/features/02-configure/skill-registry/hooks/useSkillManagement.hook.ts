import { useMemo } from "react";

import { useConfigureResourceAccessActions } from "@/features/02-configure/hooks/useConfigureResourceAccessActions.hook";
import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { useSkillScope } from "../contexts/skill-scope.context";
import { SkillTableDto } from "../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../enums/component-type.enum";

/**
 * Applies the skill scope and ownership gates used by the details page actions.
 */
export const useSkillManagement = (skill?: SkillTableDto) => {
  const scope = useSkillScope();
  const accessLevel = skill?.accessLevel ?? ResourceAccessTypeEnum.View;
  const { actions, isProd, resourceActions } = useConfigureResourceAccessActions(accessLevel);

  const isGlobalLibrary = skill?.type === ComponentTypeEnum.Platform && skill.isGlobal === true;

  const canManageFiles = useMemo(() => {
    if (!skill) return false;
    if (scope === "platform") return skill.isGlobal === true;
    const isEditor =
      skill.accessLevel === ResourceAccessTypeEnum.Personal ||
      skill.accessLevel === ResourceAccessTypeEnum.Owner ||
      skill.accessLevel === ResourceAccessTypeEnum.FullAccess ||
      skill.accessLevel === ResourceAccessTypeEnum.Edit;
    if (!isEditor) return false;
    if (skill.type !== ComponentTypeEnum.Platform) return true;
    if (scope === "tenant") return skill.isGlobal !== true;
    return false;
  }, [skill, scope]);

  return {
    actions,
    canManageFiles,
    canManageSkill: canManageFiles,
    isGlobalLibrary,
    isProd,
    resourceActions,
    scope,
  };
};
