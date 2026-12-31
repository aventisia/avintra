import { cn } from "@avplatform/ui/lib";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { StatusLine } from "@/components/card-dialog/StatusLine";
import { FolderMark } from "@/components/folder/FolderMark";
import { getFolderColor, getRandomFolderColor } from "@/utils/folder-color.util";

import { SkillFolderDto } from "../../dtos/skill-folder.dto";
import { useMoveSkillToFolder } from "../../hooks/useMoveSkillToFolder.hook";
import { MovableSkill } from "../../types/movable-skill.type";
import { canSkillUseFolder } from "../../utils/skill-folder.util";

type MoveSkillDialogProps = {
  isOpen: boolean;
  onClose: () => void;
  skill: MovableSkill;
  folders: SkillFolderDto[];
};

/**
 * Picks a compatible folder for a skill, or the unfiled list when it is already in a folder.
 */
export const MoveSkillDialog = ({ isOpen, onClose, skill, folders }: MoveSkillDialogProps) => {
  const { moveSkillAsync, isMoving } = useMoveSkillToFolder();
  const [selectedTarget, setSelectedTarget] = useState<string | null | undefined>(undefined);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const compatibleFolders = [...folders]
    .filter(
      (folder) =>
        folder.id !== skill.folderId && canSkillUseFolder(folder, skill.isGlobalPlatformSkill),
    )
    .sort((first, second) => first.name.localeCompare(second.name));
  const canUnfile = skill.folderId !== null;
  const selectedFolder =
    typeof selectedTarget === "string"
      ? compatibleFolders.find((folder) => folder.id === selectedTarget)
      : undefined;

  const handleMove = async () => {
    if (selectedTarget === undefined) return;
    setSubmitError(null);
    try {
      await moveSkillAsync({
        skillId: skill.id,
        skillName: skill.name,
        folder: selectedFolder ? { id: selectedFolder.id, name: selectedFolder.name } : null,
      });
      onClose();
    } catch (error) {
      setSubmitError(getMutationErrorMessage(error));
    }
  };

  return (
    <CardDialog
      isOpen={isOpen}
      onClose={onClose}
      isDismissLocked={isMoving}
      mark={<FolderMark color={getRandomFolderColor()} size="lg" />}
      eyebrow="Move skill"
      title={skill.name}
      footer={
        <>
          {submitError ? (
            <StatusLine tone="error">{submitError}</StatusLine>
          ) : (
            <StatusLine tone={selectedTarget !== undefined ? "pending" : "idle"}>
              {selectedTarget === null
                ? "Unfiled"
                : selectedFolder
                  ? selectedFolder.name
                  : "Choose a destination"}
            </StatusLine>
          )}
          <div className="flex shrink-0 items-center gap-2">
            <CardDialogButton onClick={onClose} disabled={isMoving}>
              Cancel
            </CardDialogButton>
            <CardDialogButton
              variant="primary"
              disabled={selectedTarget === undefined || isMoving}
              isBusy={isMoving}
              onClick={handleMove}
            >
              {selectedTarget === null ? "Remove from folder" : "Move"}
            </CardDialogButton>
          </div>
        </>
      }
    >
      <ul role="listbox" aria-label="Folders" className="space-y-1">
        {canUnfile && (
          <li>
            <button
              type="button"
              role="option"
              aria-selected={selectedTarget === null}
              onClick={() => setSelectedTarget(null)}
              className={cn(
                "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-[13px] outline-none transition hover:bg-hover focus-visible:ring-2 focus-visible:ring-focus",
                selectedTarget === null && "bg-selected text-primary-text",
              )}
            >
              <span className="grid size-7 place-items-center rounded-md bg-sunken text-muted-foreground ring-1 ring-line">
                <span aria-hidden="true">—</span>
              </span>
              <span className="min-w-0 flex-1 truncate">No folder (unfiled)</span>
            </button>
          </li>
        )}
        {compatibleFolders.map((folder) => {
          const isSelected = selectedTarget === folder.id;
          return (
            <li key={folder.id}>
              <button
                type="button"
                role="option"
                aria-selected={isSelected}
                onClick={() => setSelectedTarget(folder.id)}
                className={cn(
                  "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-[13px] outline-none transition hover:bg-hover focus-visible:ring-2 focus-visible:ring-focus",
                  isSelected && "bg-selected text-primary-text",
                )}
              >
                <FolderMark color={getFolderColor(folder)} size="sm" />
                <span className="min-w-0 flex-1 truncate">{folder.name}</span>
                {folder.isGlobal && (
                  <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex shrink-0 items-center justify-center text-ink-2 rounded-sm">
                    Global
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ul>
      {compatibleFolders.length === 0 && !canUnfile && (
        <p className="px-3 py-6 text-center text-[13px] text-muted-foreground">
          No folders are available yet.
        </p>
      )}
    </CardDialog>
  );
};
