import { FolderPlusIcon } from "@phosphor-icons/react";

import { useSkillFolderDialogStore } from "../../stores/skill-folder-dialog.store";

type NewSkillFolderTileProps = {
  isFirstFolder: boolean;
};

const getCopy = (isFirstFolder: boolean) => {
  if (isFirstFolder) {
    return {
      title: "Create your first folder",
      hint: "Group related skills, then drag skills in or use Move to folder on any skill.",
    };
  }
  return { title: "New folder", hint: "Group related skills" };
};

/**
 * Dashed tile that opens the create-folder dialog.
 */
export const NewSkillFolderTile = ({ isFirstFolder }: NewSkillFolderTileProps) => {
  const openDialog = useSkillFolderDialogStore((state) => state.openDialog);
  const { title, hint } = getCopy(isFirstFolder);

  return (
    <button
      type="button"
      onClick={() => openDialog({ kind: "create" })}
      className="group/drop flex h-full min-h-[52px] w-full items-center gap-[11px] rounded-md border border-dashed border-line bg-sunken/50 py-2.5 pl-3 pr-2 text-left text-muted-foreground outline-none transition duration-200 hover:border-focus hover:bg-focus/[0.06] hover:text-primary-text focus-visible:ring-2 focus-visible:ring-focus"
    >
      <span className="grid size-8 shrink-0 place-items-center rounded-md bg-popover ring-1 ring-border transition group-hover/drop:ring-focus/30">
        <FolderPlusIcon className="size-4" />
      </span>
      <span className="min-w-0">
        <span className="block text-[13.5px] font-semibold">{title}</span>
        <span className="block truncate text-[12px] text-muted-foreground group-hover/drop:text-primary-text/80">
          {hint}
        </span>
      </span>
    </button>
  );
};
