import { HighlightedText } from "@avplatform/ui/highlighted-text";
import { cn } from "@avplatform/ui/lib";
import { MetaLine } from "@avplatform/ui/meta-line";
import { NavLink } from "react-router-dom";

import { FolderMark } from "@/components/folder/FolderMark";
import { getFolderColor } from "@/utils/folder-color.util";
import { pluralize } from "@/utils/pluralize.util";

import { useSkillScope } from "../../contexts/skill-scope.context";
import { useMoveSkillToFolder } from "../../hooks/useMoveSkillToFolder.hook";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { useSkillDragStore } from "../../stores/skill-drag.store";
import { getSkillDropHandlers } from "../../utils/skill-drag.util";
import { SkillFolderSummary, canSkillUseFolder } from "../../utils/skill-folder.util";
import { getSkillFolderPath } from "../../utils/skill-path.util";
import { SkillFolderActionsMenu } from "../skill-folder/SkillFolderActionsMenu";

type SkillFolderTileProps = {
  summary: SkillFolderSummary;
  searchText: string;
  canManageFolder: boolean;
};

/**
 * Shelf tile that opens a skill folder and accepts dragged skills.
 */
export const SkillFolderTile = ({
  summary: { folder, visibleSkillCount },
  searchText,
  canManageFolder,
}: SkillFolderTileProps) => {
  const color = getFolderColor(folder);
  const scope = useSkillScope();
  const { isLibraryView, activeTab } = useTableTab();
  const draggedSkill = useSkillDragStore((state) => state.draggedSkill);
  const { moveSkill } = useMoveSkillToFolder();

  const canAccept = (skill: NonNullable<typeof draggedSkill>) =>
    skill.folderId !== folder.id && canSkillUseFolder(folder, skill.isGlobalPlatformSkill);
  const isDropReady = draggedSkill !== null && canAccept(draggedSkill);

  const handleDropSkill = (skill: NonNullable<typeof draggedSkill>) =>
    moveSkill({
      skillId: skill.id,
      skillName: skill.name,
      folder: { id: folder.id, name: folder.name },
    });

  return (
    <div
      {...getSkillDropHandlers(handleDropSkill, canAccept)}
      data-drop-ready={isDropReady || undefined}
      className={cn(
        "group/drop relative flex min-h-[52px] items-center gap-[11px] rounded-md bg-surface py-2.5 pl-3 pr-2 ring-1 ring-line transition-[background-color,outline-color] duration-200",
        "hover:ring-line-strong",
        "data-[drop-ready=true]:outline-dashed data-[drop-ready=true]:outline-[1.5px] data-[drop-ready=true]:outline-offset-[3px]",
        "data-[drop-active=true]:ring-[1.5px]",
        color.dropTarget,
      )}
    >
      <FolderMark
        color={color}
        className="size-8 rounded-md transition-transform duration-200 group-hover/drop:scale-105 [&>svg]:size-4"
      />
      <NavLink
        to={getSkillFolderPath(scope, folder.id, isLibraryView, activeTab)}
        draggable={false}
        className="block min-w-0 flex-1 outline-none after:absolute after:inset-0 after:rounded-md focus-visible:after:ring-2 focus-visible:after:ring-focus"
      >
        <span className="flex min-w-0 items-center gap-1.5">
          <span className="block truncate text-[13.5px] font-semibold text-ink">
            <HighlightedText text={folder.name} query={searchText} />
          </span>
          {folder.isGlobal && (
            <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex shrink-0 items-center justify-center text-ink-2 rounded-sm">
              Global
            </span>
          )}
        </span>
        <MetaLine
          className="mt-0.5 text-[12px] text-muted-foreground"
          items={[
            visibleSkillCount > 0
              ? `${visibleSkillCount} ${pluralize(visibleSkillCount, "skill")}`
              : "Empty",
            folder.description && (
              <span title={folder.description} className="relative z-[1]">
                {folder.description}
              </span>
            ),
          ]}
        />
      </NavLink>
      {canManageFolder && (
        <div className="relative z-10 opacity-0 transition-opacity focus-within:opacity-100 group-hover/drop:opacity-100 has-[[data-state=open]]:opacity-100 [@media(hover:none)]:opacity-100">
          <SkillFolderActionsMenu folder={folder} />
        </div>
      )}
    </div>
  );
};
