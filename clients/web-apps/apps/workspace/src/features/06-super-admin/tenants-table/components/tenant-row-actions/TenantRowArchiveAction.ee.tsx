import { SimpleDDMenuItem } from "@avplatform/ui/dropdown-menu";
import { ArchiveIcon, TrayArrowUpIcon } from "@phosphor-icons/react";

import { TenantArchiveStatusEnum } from "../../enums/tenant-archive-status.enum.ee";
import { useTenantArchiveAction } from "../../hooks/useTenantArchiveAction.hook.ee";

interface TenantRowArchiveActionProps {
  rowId: string;
  tenantName: string;
  archiveStatus?: TenantArchiveStatusEnum;
}

export const TenantRowArchiveAction = ({
  rowId,
  tenantName,
  archiveStatus,
}: TenantRowArchiveActionProps) => {
  const { requestArchive, requestRestore } = useTenantArchiveAction();
  const tenant = { id: rowId, name: tenantName };

  if (archiveStatus === TenantArchiveStatusEnum.Archived) {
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
