import { formatDate } from "@avplatform/ui/utils";
import { NavLink } from "react-router-dom";

import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { TABLE_TAB_QUERY_PARAM } from "../constants";
import { SkillTableDto } from "../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../enums/component-type.enum";
import { MovableSkill } from "../types/movable-skill.type";
import { getSkillDragProps } from "../utils/skill-drag.util";
import { SkillRowActions } from "./skill-row-actions/SkillRowActions";

type SkillCardProps = {
  skill: SkillTableDto;
  detailsBasePath: string;
  isLibraryView: boolean;
  tabValue: string | null;
  folderName?: string | null;
  allowToggle: boolean;
  allowGlobalToggle: boolean;
  canMove: boolean;
};

/**
 * Skill card used by the skills list and folder pages.
 */
export const SkillCard = ({
  skill,
  detailsBasePath,
  isLibraryView,
  tabValue,
  folderName,
  allowToggle,
  allowGlobalToggle,
  canMove,
}: SkillCardProps) => {
  const movableSkill: MovableSkill = {
    id: skill.id ?? "",
    name: skill.name,
    folderId: skill.folderId ?? null,
    isGlobalPlatformSkill: skill.type === ComponentTypeEnum.Platform && skill.isGlobal === true,
  };
  const canDrag = canMove && Boolean(skill.id);
  const detailsPath = `${detailsBasePath}/${skill.id}?skill=${skill.name}${
    isLibraryView && tabValue ? `&${TABLE_TAB_QUERY_PARAM}=${tabValue}` : ""
  }`;

  return (
    <div className="relative flex flex-col cursor-pointer h-36 justify-between rounded-lg border bg-surface p-2.5 transition-colors hover:border-line-strong">
      <div className="flex flex-1 flex-col">
        <div className="flex justify-between items-center">
          <div className="flex max-w-80 items-center gap-3">
            <div className="w-auto truncate text-sm font-medium">{skill.name}</div>
            {skill.accessLevel !== ResourceAccessTypeEnum.Personal && (
              <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm">
                {skill.accessLevel?.replace(/([A-Z])/g, " $1")}
              </span>
            )}
            {skill.isGlobal === true ? (
              <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm">
                Global
              </span>
            ) : skill.type === ComponentTypeEnum.Platform ? (
              <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm">
                Tenant
              </span>
            ) : null}
            {isLibraryView && skill.isActive ? (
              <span
                aria-label="Enabled"
                className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm"
              >
                Enabled
              </span>
            ) : null}
            {skill.isActive === false ? (
              <span
                aria-label="Disabled"
                className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm"
              >
                Disabled
              </span>
            ) : null}
            {folderName ? (
              <span
                title={`Folder: ${folderName}`}
                className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm"
              >
                {folderName}
              </span>
            ) : null}
          </div>
          <div className="relative z-10">
            <SkillRowActions
              rowId={skill.id || ""}
              accessLevel={skill.accessLevel}
              isTenantWideAccess={skill.isTenantWideAccess || false}
              isResourceAccessRestricted={skill.isResourceAccessRestricted || false}
              name={skill.name}
              isLibraryRow={isLibraryView}
              isGlobal={skill.isGlobal || false}
              allowToggle={allowToggle}
              allowGlobalToggle={allowGlobalToggle}
              detailsBasePath={detailsBasePath}
              isEnabled={skill.isActive ?? true}
              folderId={skill.folderId ?? null}
              canMoveSkill={canMove}
            />
          </div>
        </div>
        <span className="text-xs text-muted-foreground line-clamp-3">{skill.description}</span>
      </div>
      <div className="border-t py-2.5 h-7 w-full">
        <p className="text-xs text-muted-foreground">
          Created on {formatDate(skill.createdOn)} ·{" "}
          {skill.fileCount
            ? `${skill.fileCount} file${skill.fileCount === 1 ? "" : "s"}`
            : "No files yet"}
        </p>
      </div>
      <NavLink
        to={detailsPath}
        draggable={canDrag}
        {...getSkillDragProps(movableSkill, canDrag)}
        aria-label={skill.name}
        className="absolute inset-0 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-focus"
      />
    </div>
  );
};
