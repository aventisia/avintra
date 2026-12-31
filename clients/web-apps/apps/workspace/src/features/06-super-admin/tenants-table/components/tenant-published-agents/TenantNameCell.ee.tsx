import { Badge } from "@avplatform/ui/badge";
import { cn } from "@avplatform/ui/lib";
import { useNavigate } from "react-router-dom";

import { TenantArchiveStatusEnum } from "../../enums/tenant-archive-status.enum.ee";

interface TenantNameCellProps {
  tenantId: string;
  tenantName: string;
  archiveStatus?: TenantArchiveStatusEnum;
}

export const TenantNameCell = ({ tenantId, tenantName, archiveStatus }: TenantNameCellProps) => {
  const navigate = useNavigate();
  const isArchived = archiveStatus === TenantArchiveStatusEnum.Archived;
  const isDeleted = archiveStatus === TenantArchiveStatusEnum.Deleted;

  return (
    <div className="flex min-w-0 items-center gap-2">
      <button
        type="button"
        className={cn(
          "truncate max-w-72 font-medium text-primary underline-offset-4 hover:underline",
          (isArchived || isDeleted) && "text-muted-foreground",
        )}
        title={`View published agents for ${tenantName}`}
        onClick={() => {
          navigate(`/sa/tenants/${tenantId}?tname=${encodeURIComponent(tenantName)}`);
        }}
      >
        {tenantName}
      </button>
      {isArchived && <Badge variant="secondary">Archived</Badge>}
      {isDeleted && <Badge variant="destructive">Deleted</Badge>}
    </div>
  );
};
