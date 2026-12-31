import { Switch } from "@avplatform/ui";
import { getConnectorDisplayName } from "@avplatform/ui/connector-display-name";
import { cn } from "@avplatform/ui/lib";
import { NavLink } from "react-router-dom";

import { ToolIcon } from "@/features/02-configure/tools/components/ToolIcon";
import { ToolsLibraryPanel } from "@/features/02-configure/tools/components/ToolsLibraryPanel";
import { type ToolDto } from "@/features/02-configure/tools/dtos/index";
import { useTenantLibraryTools } from "@/features/02-configure/tools/hooks/useTenantLibraryTools.hook";
import { getScopedToolDetailsPath } from "@/features/02-configure/tools/utils/tool-details-path.util";

const LIBRARY_BASE_PATH = "/tenant/tools-library";

/**
 * Tenant tool library: switches a library tool on or off for this tenant. Off
 * hides it from user connectors and Home chat. The catalog itself is managed
 * by the super admin.
 */
export const TenantToolsLibraryPage = () => {
  const { tools, isLoading, isError, canToggle, isPending, toggle } = useTenantLibraryTools();

  return (
    <div className="space-y-4 pb-4 pt-[17px]">
      <div>
        <h1 className="text-heading text-ink">Tool library</h1>
        <p className="mt-1 max-w-2xl text-[12.5px] leading-5 text-muted-foreground">
          Turning a tool off hides it from this tenant&apos;s user connectors and Home chat. Library
          tools themselves are managed by the super admin.
        </p>
      </div>

      <ToolsLibraryPanel
        tools={tools}
        isLoading={isLoading}
        isError={isError}
        persistKey="tenant-tools-library"
        renderCard={(tool) => (
          <TenantToolCard
            key={tool.id}
            tool={tool}
            canToggle={canToggle}
            isPending={isPending}
            onToggle={(isEnabled) => tool.id && toggle({ id: tool.id, isEnabled })}
          />
        )}
      />
    </div>
  );
};

const TenantToolCard = ({
  tool,
  canToggle,
  isPending,
  onToggle,
}: {
  tool: ToolDto;
  canToggle: boolean;
  isPending: boolean;
  onToggle: (isEnabled: boolean) => void;
}) => {
  const isHardDisabled = Boolean(tool.isDisabled);
  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-lg border bg-surface px-4 py-3.5",
        tool.isActive ? "border-line" : "border-line/70 bg-sunken/40",
      )}
    >
      <ToolIcon
        name={tool.name}
        iconUrl={tool.iconUrl}
        className="mt-0.5 size-8"
        backdropPaddingClassName="dark:p-1"
      />
      <div className="min-w-0 flex-1">
        <NavLink
          to={getScopedToolDetailsPath(LIBRARY_BASE_PATH, tool.id ?? "", tool.name)}
          className="block truncate text-sm font-medium text-ink hover:underline"
        >
          {getConnectorDisplayName(tool.name)}
        </NavLink>
        <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">
          {tool.description || "Library tool"}
        </p>
        <p className="mt-1 text-[11.5px] text-muted-foreground">
          {isHardDisabled
            ? "Disabled in the catalog"
            : tool.isActive
              ? "On for this tenant"
              : "Off for this tenant"}
        </p>
      </div>
      <Switch
        aria-label={`Make ${getConnectorDisplayName(tool.name)} available to this tenant`}
        checked={Boolean(tool.isActive) && !isHardDisabled}
        disabled={!canToggle || isHardDisabled || isPending}
        onCheckedChange={onToggle}
      />
    </div>
  );
};
