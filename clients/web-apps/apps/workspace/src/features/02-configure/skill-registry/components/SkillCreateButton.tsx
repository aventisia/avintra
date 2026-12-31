import { CrudCreateButton } from "@avplatform/ui/crud-dialog";
import { useEffect } from "react";

import { SKILL_DIALOG_ENTITIES } from "../constants";
import { useSkillScope } from "../contexts/skill-scope.context";
import { useSkillFolderDialogStore } from "../stores/skill-folder-dialog.store";

/**
 * Create skill button that preselects the folder of the folder page it is clicked from.
 */
export const SkillCreateButton = ({ folderId }: { folderId?: string | null }) => {
  const scope = useSkillScope();
  const setPreselectedCreateFolderId = useSkillFolderDialogStore(
    (state) => state.setPreselectedCreateFolderId,
  );

  useEffect(() => () => setPreselectedCreateFolderId(null), [setPreselectedCreateFolderId]);

  return (
    <CrudCreateButton
      buttonText="Create skill"
      entity={SKILL_DIALOG_ENTITIES[scope]}
      beforeOpen={() => setPreselectedCreateFolderId(folderId ?? null)}
    />
  );
};
