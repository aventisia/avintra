import { CrudRowAction } from "@avplatform/ui/crud-dialog";
import { DropdownMenuSeparator } from "@avplatform/ui/dropdown-menu";
import { TableCNRowActionsMenu } from "@avplatform/ui/table-cn";

import { TenantRowArchiveAction } from "./TenantRowArchiveAction.ee";
import { TenantRowDeleteAction } from "./TenantRowDeleteAction.ee";
import { TenantSwitchRowAction } from "./TenantSwitchRowAction.ee";

interface TenantRowActionsProps {
  rowId: string;
  tenantName: string;
  isArchived: boolean;
}

export const TenantRowActions = ({ rowId, tenantName, isArchived }: TenantRowActionsProps) => {
  return (
    // Dropdown menu for tenant table row action */}
    <TableCNRowActionsMenu ariaLabel="Open tenant actions">
      {/* View the tenant details */}
      <CrudRowAction rowId={rowId} crudAction="read" entity="tenant" />

      {isArchived ? (
        <TenantRowArchiveAction rowId={rowId} tenantName={tenantName} isArchived />
      ) : (
        <>
          {/* Edit tenant details */}
          <CrudRowAction rowId={rowId} crudAction="update" entity="tenant" />

          <TenantSwitchRowAction rowId={rowId} />

          <TenantRowArchiveAction rowId={rowId} tenantName={tenantName} isArchived={false} />
        </>
      )}

      {/* DropdownMenuSeparator component */}
      <DropdownMenuSeparator />

      {/* Triggers Tenant delete alert dialog  */}
      <TenantRowDeleteAction rowId={rowId} />
    </TableCNRowActionsMenu>
  );
};
