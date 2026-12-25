import { SimpleDDMenuItem } from "@avplatform/ui/dropdown-menu";
import { ArchiveIcon, TrayArrowUpIcon } from "@phosphor-icons/react";

import { useTenantArchiveAction } from "../../hooks/useTenantArchiveAction.hook.ee";

interface TenantRowArchiveActionProps {
  rowId: string;
  tenantName: string;
  isArchived: boolean;
}

/**
 * Archive action of a tenant, or Restore while the tenant is archived; both ask for confirmation.
 */
export const TenantRowArchiveAction = ({
  rowId,
  tenantName,
  isArchived,
}: TenantRowArchiveActionProps) => {
  const { requestArchive, requestRestore } = useTenantArchiveAction();
  const tenant = { id: rowId, name: tenantName };

  if (isArchived) {
    return (
      <SimpleDDMenuItem
        Icon={TrayArrowUpIcon}
        content="Restore"
        onClick={() => requestRestore(tenant)}
      />
    );
  }

  return (
    <SimpleDDMenuItem Icon={ArchiveIcon} content="Archive" onClick={() => requestArchive(tenant)} />
  );
};
