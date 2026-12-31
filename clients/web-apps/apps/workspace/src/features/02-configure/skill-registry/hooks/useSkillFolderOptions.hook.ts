import { type ISelectOption } from "@avplatform/ui/types";
import { useMemo } from "react";

import { NO_SKILL_FOLDER_VALUE } from "../constants";
import { useSkillScope } from "../contexts/skill-scope.context";
import { useFetchSkillFolders } from "./useFetchSkillFolders.hook";

/**
 * Folder picker options for the create-skill dialogs: platform scope offers platform folders
 * only, other scopes offer platform folders and the current tenant's folders.
 */
export const useSkillFolderOptions = (): ISelectOption[] => {
  const scope = useSkillScope();
  const { folders } = useFetchSkillFolders();

  return useMemo(() => {
    const eligibleFolders = [...(folders ?? [])]
      .filter((folder) => (scope === "platform" ? folder.isGlobal : true))
      .sort((first, second) => first.name.localeCompare(second.name));

    return [
      { value: NO_SKILL_FOLDER_VALUE, label: "No folder" },
      ...eligibleFolders.map((folder) => ({
        value: folder.id,
        label: folder.name,
        description: folder.isGlobal ? "Platform folder" : "Tenant folder",
      })),
    ];
  }, [folders, scope]);
};
