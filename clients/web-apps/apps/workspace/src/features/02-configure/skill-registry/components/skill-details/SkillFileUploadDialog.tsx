import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";

import { useSkillFilesDialogStore } from "../../stores/skill-files-upload-dialog.store";
import { SkillAddFileForm } from "./SkillAddFileForm";

export const SkillFileUploadDialog = ({
  skillId,
  skillName,
  existingFileNames,
  onAdded,
}: {
  skillId: string;
  skillName: string;
  existingFileNames: string[];
  onAdded?: (addedFileName?: string) => void;
}) => {
  const { showDialog, setShowDialog } = useSkillFilesDialogStore(
    useShallow((state) => ({
      showDialog: state.showDialog,
      setShowDialog: state.setShowDialog,
    })),
  );

  useEffect(() => {
    return () => setShowDialog(false);
  }, [setShowDialog]);

  if (!showDialog) return null;

  return (
    <SkillAddFileForm
      skillId={skillId}
      skillName={skillName}
      existingFileNames={existingFileNames}
      onCompleted={(addedFileNames) => {
        setShowDialog(false);
        if (addedFileNames?.[0]) onAdded?.(addedFileNames[0]);
      }}
    />
  );
};
