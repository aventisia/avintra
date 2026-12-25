import { Badge } from "@avplatform/ui/badge";
import { cn } from "@avplatform/ui/lib";
import { useNavigate } from "react-router-dom";

interface TenantNameCellProps {
  tenantId: string;
  tenantName: string;
  isArchived?: boolean;
}

export const TenantNameCell = ({ tenantId, tenantName, isArchived }: TenantNameCellProps) => {
  const navigate = useNavigate();

  return (
    <div className="flex min-w-0 items-center gap-2">
      <button
        type="button"
        className={cn(
          "truncate max-w-72 font-medium text-primary underline-offset-4 hover:underline",
          isArchived && "text-muted-foreground",
        )}
        title={`View published agents for ${tenantName}`}
        onClick={() => {
          navigate(`/sa/tenants/${tenantId}?tname=${encodeURIComponent(tenantName)}`);
        }}
      >
        {tenantName}
      </button>
      {isArchived && <Badge variant="secondary">Archived</Badge>}
    </div>
  );
};
