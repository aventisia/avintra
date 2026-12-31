import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";

import { useSkillScope } from "../../contexts/skill-scope.context";
import { SkillFolderDto } from "../../dtos/skill-folder.dto";
import { useSkillFolderDialogStore } from "../../stores/skill-folder-dialog.store";
import { MoveSkillDialog } from "./MoveSkillDialog";
import { SkillFolderDeleteDialog } from "./SkillFolderDeleteDialog";
import { SkillFolderFormDialog } from "./SkillFolderFormDialog";

/**
 * Renders the skill folder dialog opened through the skill folder dialog store; closes it when
 * the page unmounts.
 */
export const SkillFolderDialogs = ({ folders }: { folders: SkillFolderDto[] }) => {
  const scope = useSkillScope();
  const { dialog, isOpen, openCount, closeDialog } = useSkillFolderDialogStore(
    useShallow((state) => ({
      dialog: state.dialog,
      isOpen: state.isOpen,
      openCount: state.openCount,
      closeDialog: state.closeDialog,
    })),
  );

  useEffect(() => closeDialog, [closeDialog]);

  if (!dialog) return null;

  switch (dialog.kind) {
    case "create":
      return (
        <SkillFolderFormDialog
          key={openCount}
          isOpen={isOpen}
          onClose={closeDialog}
          folders={folders}
          scope={scope}
        />
      );
    case "edit":
      return (
        <SkillFolderFormDialog
          key={openCount}
          isOpen={isOpen}
          onClose={closeDialog}
          folders={folders}
          scope={scope}
          folder={dialog.folder}
        />
      );
    case "delete":
      return (
        <SkillFolderDeleteDialog
          key={openCount}
          isOpen={isOpen}
          onClose={closeDialog}
          folder={dialog.folder}
        />
      );
    case "move":
      return (
        <MoveSkillDialog
          key={openCount}
          isOpen={isOpen}
          onClose={closeDialog}
          skill={dialog.skill}
          folders={folders}
        />
      );
  }
};
