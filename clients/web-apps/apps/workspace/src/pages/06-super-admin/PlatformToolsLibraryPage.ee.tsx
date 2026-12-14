import { EmptyState } from "@avplatform/ui";
import { Switch } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { MagnifyingGlassIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import {
  getGlobalPlatformTools,
  setToolGlobalState,
} from "@/features/02-configure/tools/apis/tools.apis";
import { ToolIcon } from "@/features/02-configure/tools/components/ToolIcon";
import { DATA_QUERY_KEY } from "@/features/02-configure/tools/constants/tools-table.constants";
import { type ToolDto } from "@/features/02-configure/tools/dtos/index";

const PLATFORM_TOOLS_QUERY_KEY = ["platform-tools-global"] as const;

/**
 * Super-admin platform tool library: switches a library tool on or off for
 * every tenant. Off hides it from tenant libraries, user catalogs and Home chat.
 */
export const PlatformToolsLibraryPage = () => {
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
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

  const tools = useMemo(() => {
    const rows = toolsQuery.data?.data ?? [];
    const needle = query.trim().toLowerCase();
    return needle
      ? rows.filter(
          (tool) =>
            tool.name.toLowerCase().includes(needle) ||
            (tool.description ?? "").toLowerCase().includes(needle),
        )
      : rows;
  }, [query, toolsQuery.data]);

  return (
    <div className="space-y-4 pb-4 pt-[17px]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-heading text-ink">Tool library</h1>
          <p className="mt-1 max-w-2xl text-[12.5px] leading-5 text-muted-foreground">
            Turning a tool off hides it from every tenant's library, user connectors and Home chat,
            and stops it running anywhere. A tool that is on here still needs each tenant to switch
            it on for themselves.
          </p>
        </div>
        <label className="flex h-9 items-center gap-2 rounded-md border border-line bg-surface px-3">
          <MagnifyingGlassIcon className="size-4 shrink-0 text-muted-foreground" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search tools…"
            aria-label="Search tools"
            className="w-52 bg-transparent text-[13px] text-ink outline-none placeholder:text-muted-foreground"
          />
        </label>
      </div>

      {toolsQuery.isLoading ? (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {[...Array(9)].map((_, index) => (
            <div
              key={index}
              className="h-28 animate-pulse rounded-lg border border-line bg-sunken"
            />
          ))}
        </div>
      ) : toolsQuery.isError ? (
        <p
          role="alert"
          className="rounded-lg border border-bad/30 bg-bad/5 px-4 py-3 text-sm text-bad"
        >
          The tool library could not be loaded. Refresh the page to try again.
        </p>
      ) : tools.length === 0 ? (
        <EmptyState
          className="rounded-lg border bg-surface py-8"
          primaryMessage="No tools found"
          secondaryMessage={query ? "Try a different search." : undefined}
        />
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {tools.map((tool) => (
            <PlatformToolCard
              key={tool.id}
              tool={tool}
              isPending={toggleMutation.isPending && toggleMutation.variables?.id === tool.id}
              onToggle={(isEnabled) => tool.id && toggleMutation.mutate({ id: tool.id, isEnabled })}
            />
          ))}
        </div>
      )}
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
      <ToolIcon name={tool.name} iconUrl={tool.iconUrl} className="mt-0.5 size-8" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-ink">{tool.name}</p>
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
        aria-label={`Make ${tool.name} available to tenants`}
        checked={tool.isGlobalActive && !isHardDisabled}
        disabled={isHardDisabled || isPending}
        onCheckedChange={onToggle}
      />
    </div>
  );
};
