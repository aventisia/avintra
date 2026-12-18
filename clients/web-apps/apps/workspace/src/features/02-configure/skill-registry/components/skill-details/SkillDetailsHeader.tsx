import { LockedActionTooltip, useActionLock } from "@avplatform/ui/action-lock";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import { useCrudDialogUrlState } from "@avplatform/ui/crud-dialog";
import { DropdownMenuSeparator, SimpleDDMenuItem } from "@avplatform/ui/dropdown-menu";
import { toast } from "@avplatform/ui/sonner";
import { TableCNRowActionsMenu } from "@avplatform/ui/table-cn";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { DownloadSimpleIcon, NotePencilIcon, PlusIcon } from "@phosphor-icons/react";
import { useMemo } from "react";

import { ResourceFlowAccessRowAction } from "@/features/resource-flow-access/components/common-row-actions/ResourceFlowAccessRowAction";
import { RemoveResourceRowAction } from "@/features/resource-user-access/components/common-row-actions/RemoveResourceRowAction";
import { ResourceUserAccessRowAction } from "@/features/resource-user-access/components/common-row-actions/ResourceUserAccessRowAction";
import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";
import { ResourceTypeEnum } from "@/features/resource-user-access/enums/resource-type-enum";

import { downloadSkillZip } from "../../apis/skill-registry-file.apis";
import {
  SKILL_DIALOG_ENTITIES,
  SKILL_SCOPE_BASE_PATHS,
  TABLE_TAB_QUERY_PARAM,
} from "../../constants";
import { useSkillScope } from "../../contexts/skill-scope.context";
import { SkillTableDto } from "../../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../../enums/component-type.enum";
import { useFetchSkillById } from "../../hooks/useFetchSkillById.hook";
import { useSkillManagement } from "../../hooks/useSkillManagement.hook";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { useSkillFilesDialogStore } from "../../stores/skill-files-upload-dialog.store";
import { SkillRowToggleEnabledAction } from "../skill-row-actions/SkillRowToggleEnabledAction";
import { SkillRowToggleGlobalAction } from "../skill-row-actions/SkillRowToggleGlobalAction";
import { SkillDetailsDeleteAction } from "./SkillDetailsDeleteAction";
import { TableHeading } from "./TableHeading";

const statusOf = (skill?: SkillTableDto) => {
  if (!skill) return "Active";
  if (skill.isDisabled) return "Disabled";
  if (skill.isActive === false) return skill.isTenantDisabled ? "Disabled for tenant" : "Disabled";
  return "Active";
};

const formatAccessLevel = (accessLevel?: ResourceAccessTypeEnum) =>
  accessLevel?.replace(/([A-Z])/g, " $1") ?? "Personal";

/**
 * Header for the skill details page with live metadata, badges, primary actions and actions menu.
 */
export const SkillDetailsHeader = ({
  skillId,
  skillName,
  activeView,
  onViewChange,
  allowLeave,
}: {
  skillId: string;
  skillName: string;
  activeView: "contents" | "versions";
  onViewChange: (view: "contents" | "versions") => void;
  allowLeave?: () => void;
}) => {
  const scope = useSkillScope();
  const { locked } = useActionLock();
  const { isLibraryView, activeTab, queryKey } = useTableTab();
  const { openCrudDialog } = useCrudDialogUrlState();
  const { data: skillResponse } = useFetchSkillById(skillId);
  const skill = skillResponse?.data;
  const liveSkillName = skill?.name?.trim() || skillName;
  const { actions, canManageFiles, canManageSkill, isGlobalLibrary, isProd, resourceActions } =
    useSkillManagement(skill);
  const { setShowDialog } = useSkillFilesDialogStore();

  const listPath = useMemo(() => {
    if (scope === "space" && isLibraryView) {
      return `${SKILL_SCOPE_BASE_PATHS[scope]}?${TABLE_TAB_QUERY_PARAM}=platform`;
    }
    if (scope === "tenant" && activeTab) {
      return `${SKILL_SCOPE_BASE_PATHS[scope]}?${TABLE_TAB_QUERY_PARAM}=${activeTab}`;
    }
    return SKILL_SCOPE_BASE_PATHS[scope];
  }, [activeTab, isLibraryView, scope]);

  const isEnabled = skill?.isActive ?? true;
  const canEditDetails = canManageSkill && actions.update;
  const showRemoveAction =
    !isLibraryView &&
    skill !== undefined &&
    skill.accessLevel !== ResourceAccessTypeEnum.Owner &&
    skill.accessLevel !== ResourceAccessTypeEnum.Personal;
  const showEditAction = canManageSkill && actions.update;
  const showShareAction = canManageSkill && !isLibraryView && resourceActions.share;
  const showFlowAccessAction = canManageSkill && !isLibraryView && actions.update;
  const showTenantToggle =
    isLibraryView && scope === "tenant" && skill !== undefined && !isGlobalLibrary;
  const showGlobalToggle =
    isLibraryView && scope === "platform" && skill !== undefined && isGlobalLibrary;
  const showTenantGlobalToggle =
    isLibraryView && scope === "tenant" && skill !== undefined && isGlobalLibrary;
  const showDeleteAction = canManageSkill && resourceActions.delete;
  const hasTrailingActions = showDeleteAction || showRemoveAction;

  const handleDownload = () => {
    downloadSkillZip(skillId)
      .then((blob) => {
        const url = window.URL.createObjectURL(blob as Blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${liveSkillName}.zip`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        window.URL.revokeObjectURL(url);
      })
      .catch((error) => toast.error(getMutationErrorMessage(error)));
  };

  const status = statusOf(skill);
  const statusVariant =
    status === "Active" ? "completed" : status === "Disabled" ? "failed" : "secondary";
  const description = skill?.description?.trim() || "No description yet.";

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <TableHeading skillName={liveSkillName} />
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
          {canEditDetails && skill?.id && (
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                openCrudDialog({
                  entity: SKILL_DIALOG_ENTITIES[scope],
                  crudAction: "update",
                  rowId: skillId,
                })
              }
            >
              <NotePencilIcon className="mr-1 size-3.5" />
              Edit skill
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={handleDownload}>
            <DownloadSimpleIcon className="mr-1 size-3.5" />
            Download
          </Button>
          {canManageFiles && (
            <LockedActionTooltip>
              <Button size="sm" disabled={locked} onClick={() => setShowDialog(true)}>
                <PlusIcon className="mr-1 size-3.5" />
                Add file
              </Button>
            </LockedActionTooltip>
          )}
          <TableCNRowActionsMenu ariaLabel="Open skill actions" contentClassName="w-48 min-w-48">
            <SimpleDDMenuItem
              Icon={DownloadSimpleIcon}
              content="Download"
              onClick={handleDownload}
            />
            {showEditAction && (
              <SimpleDDMenuItem
                Icon={NotePencilIcon}
                content="Edit skill"
                onClick={() =>
                  openCrudDialog({
                    entity: SKILL_DIALOG_ENTITIES[scope],
                    crudAction: "update",
                    rowId: skillId,
                  })
                }
              />
            )}
            {showFlowAccessAction && (
              <ResourceFlowAccessRowAction
                rowId={skillId}
                resourceName={liveSkillName}
                resourceType={ResourceTypeEnum.Skill}
                isRestricted={skill?.isResourceAccessRestricted ?? false}
                disabled={isProd}
              />
            )}
            {showShareAction && (
              <ResourceUserAccessRowAction
                rowId={skillId}
                isTenantWideAccess={skill?.isTenantWideAccess ?? false}
                resourceType={ResourceTypeEnum.Skill}
                resourceName={liveSkillName}
              />
            )}
            {showGlobalToggle && skill && (
              <SkillRowToggleGlobalAction
                skillId={skillId}
                skillName={liveSkillName}
                isEnabled={isEnabled}
              />
            )}
            {showTenantToggle && skill && (
              <SkillRowToggleEnabledAction skillId={skillId} isEnabled={isEnabled} />
            )}
            {showTenantGlobalToggle && skill && (
              <SkillRowToggleEnabledAction skillId={skillId} isEnabled={isEnabled} />
            )}
            {hasTrailingActions && <DropdownMenuSeparator />}
            {showRemoveAction && <RemoveResourceRowAction queryKey={queryKey} rowId={skillId} />}
            {showDeleteAction && (
              <SkillDetailsDeleteAction
                skillId={skillId}
                skillName={liveSkillName}
                listPath={listPath}
                allowLeave={allowLeave}
              />
            )}
          </TableCNRowActionsMenu>
        </div>
      </div>
      <div className="min-w-0">
        <div className="ml-1 flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold tracking-tight text-ink">{liveSkillName}</h1>
          <Badge variant={statusVariant}>{status}</Badge>
          <Badge variant="outline">
            {isGlobalLibrary
              ? "Global library"
              : skill?.type === ComponentTypeEnum.Platform
                ? "Tenant library"
                : "Custom skill"}
          </Badge>
          {skill && <Badge variant="secondary">{formatAccessLevel(skill.accessLevel)}</Badge>}
          {skill?.isTenantWideAccess && <Badge variant="secondary">Tenant-wide</Badge>}
        </div>
        <p
          className="ml-1 mt-1 line-clamp-2 w-full text-[13px] leading-5 text-muted-foreground"
          title={description}
        >
          {description}
        </p>
      </div>

      <div className="flex items-center gap-5 border-b border-line">
        <button
          type="button"
          className={`relative h-9 px-0.5 text-body-sm font-semibold transition-colors ${
            activeView === "contents"
              ? "text-ink after:absolute after:inset-x-0 after:-bottom-px after:h-0.5 after:rounded-t-[2px] after:bg-indicator"
              : "text-muted-foreground hover:text-ink"
          }`}
          onClick={() => onViewChange("contents")}
        >
          Contents
        </button>
        <button
          type="button"
          className={`relative h-9 px-0.5 text-body-sm font-semibold transition-colors ${
            activeView === "versions"
              ? "text-ink after:absolute after:inset-x-0 after:-bottom-px after:h-0.5 after:rounded-t-[2px] after:bg-indicator"
              : "text-muted-foreground hover:text-ink"
          }`}
          onClick={() => onViewChange("versions")}
        >
          Version history
        </button>
      </div>
    </div>
  );
};
