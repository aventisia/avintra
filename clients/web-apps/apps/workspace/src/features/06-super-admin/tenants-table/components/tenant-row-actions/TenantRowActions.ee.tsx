import { CrudRowAction } from "@avplatform/ui/crud-dialog";
import { DropdownMenuSeparator } from "@avplatform/ui/dropdown-menu";
import { TableCNRowActionsMenu } from "@avplatform/ui/table-cn";

import { TenantArchiveStatusEnum } from "../../enums/tenant-archive-status.enum.ee";
import { TenantRowArchiveAction } from "./TenantRowArchiveAction.ee";
import { TenantRowDeleteAction } from "./TenantRowDeleteAction.ee";
import { TenantSwitchRowAction } from "./TenantSwitchRowAction.ee";

interface TenantRowActionsProps {
  rowId: string;
  tenantName: string;
  archiveStatus?: TenantArchiveStatusEnum;
}

export const TenantRowActions = ({ rowId, tenantName, archiveStatus }: TenantRowActionsProps) => {
  const isDeleted = archiveStatus === TenantArchiveStatusEnum.Deleted;
  const isArchived = archiveStatus === TenantArchiveStatusEnum.Archived;

  return (
    <TableCNRowActionsMenu ariaLabel="Open tenant actions">
      <CrudRowAction rowId={rowId} crudAction="read" entity="tenant" />

      {!isDeleted && !isArchived && (
        <CrudRowAction rowId={rowId} crudAction="update" entity="tenant" />
      )}

      {!isDeleted && <TenantSwitchRowAction rowId={rowId} />}

      {!isDeleted && (
        <TenantRowArchiveAction
          rowId={rowId}
          tenantName={tenantName}
          archiveStatus={archiveStatus}
        />
      )}

      {!isDeleted && (
        <>
          <DropdownMenuSeparator />

          <TenantRowDeleteAction rowId={rowId} />
        </>
      )}
    </TableCNRowActionsMenu>
  );
};
