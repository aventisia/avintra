import { Switch } from "@avplatform/ui";
import { getConnectorDisplayName } from "@avplatform/ui/connector-display-name";
import { cn } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink } from "react-router-dom";

import {
  getGlobalPlatformTools,
  setToolGlobalState,
} from "@/features/02-configure/tools/apis/tools.apis";
import { ToolIcon } from "@/features/02-configure/tools/components/ToolIcon";
import { ToolsLibraryPanel } from "@/features/02-configure/tools/components/ToolsLibraryPanel";
import { DATA_QUERY_KEY } from "@/features/02-configure/tools/constants/tools-table.constants";
import { type ToolDto } from "@/features/02-configure/tools/dtos/index";
import { getScopedToolDetailsPath } from "@/features/02-configure/tools/utils/tool-details-path.util";

const PLATFORM_TOOLS_QUERY_KEY = ["platform-tools-global"] as const;
const LIBRARY_BASE_PATH = "/sa/tools-library";

/**
 * Super-admin platform tool library: switches a library tool on or off for
 * every tenant. Off hides it from tenant libraries, user catalogs and Home chat.
 */
export const PlatformToolsLibraryPage = () => {
  const queryClient = useQueryClient();
  const toolsQuery = useQuery({
    queryKey: PLATFORM_TOOLS_QUERY_KEY,
    queryFn: getGlobalPlatformTools,
    staleTime: 30_000,
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, isEnabled }: { id: string; isEnabled: boolean }) =>
      setToolGlobalState(id, isEnabled),
    onSuccess: (response) => {
      toast.success(response.message || "Tool library updated");
      void queryClient.invalidateQueries({ queryKey: PLATFORM_TOOLS_QUERY_KEY });
      void queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });

  return (
    <div className="space-y-4 pb-4 pt-[17px]">
      <div>
        <h1 className="text-heading text-ink">Tool library</h1>
        <p className="mt-1 max-w-2xl text-[12.5px] leading-5 text-muted-foreground">
          Turning a tool off hides it from every tenant's library, user connectors and Home chat,
          and stops it running anywhere. A tool that is on here still needs each tenant to switch it
          on for themselves.
        </p>
      </div>

      <ToolsLibraryPanel
        tools={toolsQuery.data?.data ?? []}
        isLoading={toolsQuery.isLoading}
        isError={toolsQuery.isError}
        persistKey="platform-tools-library"
        renderCard={(tool) => (
          <PlatformToolCard
            key={tool.id}
            tool={tool}
            isPending={toggleMutation.isPending && toggleMutation.variables?.id === tool.id}
            onToggle={(isEnabled) => tool.id && toggleMutation.mutate({ id: tool.id, isEnabled })}
          />
        )}
      />
    </div>
  );
};

const PlatformToolCard = ({
  tool,
  isPending,
  onToggle,
}: {
  tool: ToolDto;
  isPending: boolean;
  onToggle: (isEnabled: boolean) => void;
}) => {
  const isHardDisabled = Boolean(tool.isDisabled);
  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-lg border bg-surface px-4 py-3.5",
        tool.isGlobalActive ? "border-line" : "border-line/70 bg-sunken/40",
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
            : tool.isGlobalActive
              ? "On here; each tenant still switches it on"
              : "Off for every tenant"}
        </p>
      </div>
      <Switch
        aria-label={`Make ${getConnectorDisplayName(tool.name)} available to tenants`}
        checked={tool.isGlobalActive && !isHardDisabled}
        disabled={isHardDisabled || isPending}
        onCheckedChange={onToggle}
      />
    </div>
  );
};
