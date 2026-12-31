import { useUserSessionStore } from "@avplatform/ui/stores";
import { useShallow } from "zustand/react/shallow";

import { ROLE_OM } from "@/constants/roles";
import { useEnvironmentStore } from "@/stores/environment-store";

import { useSkillScope } from "../contexts/skill-scope.context";
import { SkillTableDto } from "../dtos/skill-table.dto";
import { canMoveSkillInScope } from "../utils/skill-move-permission.util";
import { useTableTab } from "./useTableTab.hook";

/**
 * Whether the current page and access allow moving a skill into or out of a folder.
 */
export const useCanMoveSkill = () => {
  const scope = useSkillScope();
  const { isLibraryView, activeTab } = useTableTab();
  const env = useEnvironmentStore((state) => state.env);
  const { userSession } = useUserSessionStore(
    useShallow((state) => ({ userSession: state.userSession })),
  );
  const isProd = env === "prod";
  const isOM = (userSession?.userRoles ?? []).includes(ROLE_OM);

  return (skill: SkillTableDto) =>
    canMoveSkillInScope({ skill, scope, activeTab, isLibraryView, isProd, isOM });
};
