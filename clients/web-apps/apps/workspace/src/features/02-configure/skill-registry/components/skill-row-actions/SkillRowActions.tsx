import { CrudRowAction } from "@avplatform/ui/crud-dialog";
import { DropdownMenuSeparator, SimpleDDMenuItem } from "@avplatform/ui/dropdown-menu";
import { TableCNRowActionsMenu } from "@avplatform/ui/table-cn";
import { ArrowSquareOutIcon, FolderOpenIcon, FoldersIcon } from "@phosphor-icons/react";
import { useNavigate } from "react-router-dom";

import { useConfigureResourceAccessActions } from "@/features/02-configure/hooks/useConfigureResourceAccessActions.hook";
import { ResourceFlowAccessRowAction } from "@/features/resource-flow-access/components/common-row-actions/ResourceFlowAccessRowAction";
import { RemoveResourceRowAction } from "@/features/resource-user-access/components/common-row-actions/RemoveResourceRowAction";
import { ResourceUserAccessRowAction } from "@/features/resource-user-access/components/common-row-actions/ResourceUserAccessRowAction";
import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";
import { ResourceTypeEnum } from "@/features/resource-user-access/enums/resource-type-enum";

import { SKILL_DIALOG_ENTITIES, TABLE_TAB_QUERY_PARAM } from "../../constants";
import { useSkillScope } from "../../contexts/skill-scope.context";
import { useMoveSkillToFolder } from "../../hooks/useMoveSkillToFolder.hook";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { useSkillFolderDialogStore } from "../../stores/skill-folder-dialog.store";
import { SkillRowDeleteAction } from "./SkillRowDeleteAction";
import { SkillRowToggleEnabledAction } from "./SkillRowToggleEnabledAction";
import { SkillRowToggleGlobalAction } from "./SkillRowToggleGlobalAction";

interface SkillRowActionsProps {
  rowId: string;
  name: string;
  accessLevel: ResourceAccessTypeEnum;
  isTenantWideAccess: boolean;
  isResourceAccessRestricted: boolean;
  isLibraryRow?: boolean;
  isGlobal?: boolean;
  allowToggle?: boolean;
  allowGlobalToggle?: boolean;
  detailsBasePath?: string;
  isEnabled?: boolean;
  folderId?: string | null;
  canMoveSkill?: boolean;
}

export const SkillRowActions = ({
  rowId,
  name,
  accessLevel,
  isTenantWideAccess,
  isResourceAccessRestricted,
  isLibraryRow = false,
  isGlobal = false,
  allowToggle = false,
  allowGlobalToggle = false,
  detailsBasePath = "/configure/skill-registry",
  isEnabled = false,
  folderId = null,
  canMoveSkill = false,
}: SkillRowActionsProps) => {
  const navigate = useNavigate();
  const openFolderDialog = useSkillFolderDialogStore((state) => state.openDialog);
  const { moveSkill } = useMoveSkillToFolder();

  const { actions, isProd, resourceActions } = useConfigureResourceAccessActions(accessLevel);

  const { isLibraryView, activeTab, queryKey } = useTableTab();
  const scope = useSkillScope();
  const dialogEntity = SKILL_DIALOG_ENTITIES[scope];

  // Curation is scope-separated: the space Library tab is read-only browse, the
  // tenant page manages tenant rows, and the platform page manages global rows.
  // A global row is therefore manageable only from the SA route even when the
  // viewer holds every role; reachability stays scope-based with no role branches.
  const isOwnedLibraryRow =
    accessLevel === ResourceAccessTypeEnum.Personal ||
    accessLevel === ResourceAccessTypeEnum.Owner ||
    accessLevel === ResourceAccessTypeEnum.FullAccess;
  const canManageRow = !isLibraryRow
    ? true
    : scope === "platform"
      ? isGlobal
      : scope === "tenant"
        ? !isGlobal && isOwnedLibraryRow
        : false;

  // The trailing separator only renders when a delete or remove action follows
  // it, so read-only library rows show a clean View-only menu.
  const showRemoveAction =
    !isLibraryRow &&
    accessLevel !== ResourceAccessTypeEnum.Owner &&
    accessLevel !== ResourceAccessTypeEnum.Personal;
  const hasTrailingActions = (canManageRow && resourceActions.delete) || showRemoveAction;

  return (
    // Dropdown menu for skill table row action
    <TableCNRowActionsMenu ariaLabel="Open skill actions" contentClassName="w-44 min-w-44">
      {actions?.read && (
        <SimpleDDMenuItem
          Icon={ArrowSquareOutIcon}
          onClick={(e) => {
            e.stopPropagation();
            navigate(
              `${detailsBasePath}/${rowId}?skill=${name}${
                isLibraryView
                  ? `&${TABLE_TAB_QUERY_PARAM}=${
                      scope === "tenant" ? (activeTab ?? "tenant") : "platform"
                    }`
                  : ""
              }`,
            );
          }}
          content="Open"
        />
      )}
      {/* Edit skill details (scoped curation: globals on the SA route, tenant rows on the tenant route) */}
      {canManageRow && actions?.update && (
        <CrudRowAction rowId={rowId} crudAction="update" entity={dialogEntity} />
      )}
      {/* Enable or disable a global skill platform-wide */}
      {isLibraryRow && isGlobal && allowGlobalToggle && (
        <SkillRowToggleGlobalAction skillId={rowId} skillName={name} isEnabled={isEnabled} />
      )}
      {/* Enable or disable a library skill for the tenant */}
      {isLibraryRow && !isGlobal && allowToggle && (
        <SkillRowToggleEnabledAction skillId={rowId} isEnabled={isEnabled} />
      )}
      {/* Enable or disable a global skill for the tenant */}
      {isLibraryRow && isGlobal && allowToggle && (
        <SkillRowToggleEnabledAction skillId={rowId} isEnabled={isEnabled} />
      )}
      {canMoveSkill && (
        <SimpleDDMenuItem
          Icon={FolderOpenIcon}
          content="Move to folder…"
          onClick={(event) => {
            event.stopPropagation();
            openFolderDialog({
              kind: "move",
              skill: {
                id: rowId,
                name,
                folderId,
                isGlobalPlatformSkill: isLibraryRow && isGlobal,
              },
            });
          }}
        />
      )}
      {canMoveSkill && folderId && (
        <SimpleDDMenuItem
          Icon={FoldersIcon}
          content="Remove from folder"
          onClick={(event) => {
            event.stopPropagation();
            moveSkill({ skillId: rowId, skillName: name, folder: null });
          }}
        />
      )}
      {canManageRow && !isLibraryRow && actions?.update && (
        <ResourceFlowAccessRowAction
          rowId={rowId}
          resourceName={name}
          resourceType={ResourceTypeEnum.Skill}
          isRestricted={isResourceAccessRestricted}
          disabled={isProd}
        />
      )}
      {/* Share Access (library visibility is layer-based, never shared) */}
      {canManageRow && !isLibraryRow && resourceActions.share && (
        <ResourceUserAccessRowAction
          rowId={rowId}
          isTenantWideAccess={isTenantWideAccess}
          resourceType={ResourceTypeEnum.Skill}
          resourceName={name}
        />
      )}
      {/* DropdownMenuSeparator component */}
      {hasTrailingActions ? <DropdownMenuSeparator /> : null}
      {/* Skill delete alert dialog (scoped curation: globals on the SA route, tenant rows on the tenant route) */}
      {canManageRow && resourceActions.delete && <SkillRowDeleteAction rowId={rowId} />}

      {/* Remove the resource from the user's shared list (shown for rows the user doesn't own) */}
      {showRemoveAction && <RemoveResourceRowAction queryKey={queryKey} rowId={rowId} />}
    </TableCNRowActionsMenu>
  );
};
