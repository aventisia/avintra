import { MenuContent, MenuItem, MenuSeparator } from "@avplatform/ui/dropdown-menu";
import { DotsThreeIcon, FolderOpenIcon, NotePencilIcon, TrashIcon } from "@phosphor-icons/react";
import { DropdownMenu } from "radix-ui";
import { useNavigate } from "react-router-dom";

import { useSkillScope } from "../../contexts/skill-scope.context";
import { SkillFolderDto } from "../../dtos/skill-folder.dto";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { useSkillFolderDialogStore } from "../../stores/skill-folder-dialog.store";
import { getSkillFolderPath } from "../../utils/skill-path.util";

/**
 * Open, edit and delete menu of a skill folder tile.
 */
export const SkillFolderActionsMenu = ({ folder }: { folder: SkillFolderDto }) => {
  const navigate = useNavigate();
  const scope = useSkillScope();
  const { isLibraryView, activeTab } = useTableTab();
  const openDialog = useSkillFolderDialogStore((state) => state.openDialog);

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        aria-label={`Actions for folder ${folder.name}`}
        className="grid size-8 place-items-center rounded-md text-muted-foreground outline-none transition hover:bg-muted hover:text-ink-2 focus-visible:ring-2 focus-visible:ring-focus data-[state=open]:bg-muted data-[state=open]:text-ink-2"
      >
        <DotsThreeIcon className="size-4" />
      </DropdownMenu.Trigger>
      <MenuContent align="end">
        <MenuItem
          onSelect={() => navigate(getSkillFolderPath(scope, folder.id, isLibraryView, activeTab))}
        >
          <FolderOpenIcon />
          Open
        </MenuItem>
        <MenuItem onSelect={() => openDialog({ kind: "edit", folder })}>
          <NotePencilIcon />
          Edit
        </MenuItem>
        <MenuSeparator />
        <MenuItem isDestructive onSelect={() => openDialog({ kind: "delete", folder })}>
          <TrashIcon />
          Delete
        </MenuItem>
      </MenuContent>
    </DropdownMenu.Root>
  );
};
