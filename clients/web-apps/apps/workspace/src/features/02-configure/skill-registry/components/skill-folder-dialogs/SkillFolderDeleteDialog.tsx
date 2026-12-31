import { WarningIcon } from "@phosphor-icons/react";
import { useNavigate, useParams } from "react-router-dom";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FolderMark } from "@/components/folder/FolderMark";
import { getFolderColor } from "@/utils/folder-color.util";
import { pluralize } from "@/utils/pluralize.util";

import { useSkillScope } from "../../contexts/skill-scope.context";
import { SkillFolderDto } from "../../dtos/skill-folder.dto";
import { useDeleteSkillFolder } from "../../hooks/useDeleteSkillFolder.hook";
import { useFetchSkillFolders } from "../../hooks/useFetchSkillFolders.hook";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { getSkillListPath } from "../../utils/skill-path.util";

type SkillFolderDeleteDialogProps = {
  isOpen: boolean;
  onClose: () => void;
  folder: SkillFolderDto;
};

/**
 * Confirms deleting a skill folder and shows how many skills return to the unfiled list.
 */
export const SkillFolderDeleteDialog = ({
  isOpen,
  onClose,
  folder,
}: SkillFolderDeleteDialogProps) => {
  const navigate = useNavigate();
  const { folderId: currentFolderId } = useParams();
  const scope = useSkillScope();
  const { isLibraryView, activeTab } = useTableTab();
  const { folders } = useFetchSkillFolders();
  const { deleteSkillFolder, isDeleting } = useDeleteSkillFolder();

  const liveFolder = folders?.find((candidate) => candidate.id === folder.id);
  const skillCount = liveFolder?.skillCount ?? folder.skillCount;
  const skillLabel = `${skillCount} ${pluralize(skillCount, "skill")}`;

  const handleDelete = async () => {
    try {
      await deleteSkillFolder({ ...folder, skillCount });
    } catch {
      return;
    }
    onClose();
    if (currentFolderId === folder.id) {
      navigate(getSkillListPath(scope, isLibraryView, activeTab), { replace: true });
    }
  };

  return (
    <CardDialog
      isOpen={isOpen}
      onClose={onClose}
      isDismissLocked={isDeleting}
      mark={<FolderMark color={getFolderColor(folder)} size="lg" />}
      eyebrow="Delete"
      eyebrowClassName="text-bad"
      title={folder.name}
      footer={
        <>
          <p className="flex min-w-0 items-center gap-2 text-[12.5px] text-muted-foreground">
            <WarningIcon className="size-4 shrink-0 text-warn" />
            <span className="truncate">The folder can’t be restored</span>
          </p>
          <div className="flex shrink-0 items-center gap-2">
            <CardDialogButton data-autofocus onClick={onClose} disabled={isDeleting}>
              Cancel
            </CardDialogButton>
            <CardDialogButton variant="danger" onClick={handleDelete} isBusy={isDeleting}>
              {isDeleting ? "Deleting" : "Delete"}
            </CardDialogButton>
          </div>
        </>
      }
    >
      <div className="flex items-center justify-center gap-3 rounded-md bg-sunken/80 px-4 py-4 ring-1 ring-line">
        <FolderMark color={getFolderColor(folder)} size="lg" />
        <div className="min-w-0">
          <p className="truncate text-[13px] font-semibold text-ink">{folder.name}</p>
          <p className="text-[12px] text-muted-foreground">{skillLabel}</p>
        </div>
      </div>
      <p className="mt-4 text-[13px] leading-5 text-ink-2">
        {skillCount === 0 ? (
          "This folder is empty, so nothing else changes."
        ) : (
          <>
            This folder holds <span className="font-semibold text-ink">{skillLabel}</span>
            {folder.isGlobal ? " across all tenants and users." : "."} They move back to the unfiled
            list. No skill is deleted, and who can access each skill stays the same.
          </>
        )}
      </p>
    </CardDialog>
  );
};
