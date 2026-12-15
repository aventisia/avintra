import { EmptyState, Switch } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import { MagnifyingGlassIcon } from "@phosphor-icons/react";
import { useMemo, useState } from "react";

import { ToolIcon } from "@/features/02-configure/tools/components/ToolIcon";
import { type ToolDto } from "@/features/02-configure/tools/dtos/index";
import { useTenantLibraryTools } from "@/features/02-configure/tools/hooks/useTenantLibraryTools.hook";

/**
 * Tenant tool library: switches a library tool on or off for this tenant. Off
 * hides it from user connectors and Home chat. The catalog itself is managed
 * by the super admin.
 */
export const TenantToolsLibraryPage = () => {
  const [query, setQuery] = useState("");
  const { tools: rows, isLoading, isError, canToggle, isPending, toggle } = useTenantLibraryTools();

  const tools = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return needle
      ? rows.filter(
          (tool) =>
            tool.name.toLowerCase().includes(needle) ||
            (tool.description ?? "").toLowerCase().includes(needle),
        )
      : rows;
  }, [query, rows]);

  return (
    <div className="space-y-4 pb-4 pt-[17px]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-heading text-ink">Tool library</h1>
          <p className="mt-1 max-w-2xl text-[12.5px] leading-5 text-muted-foreground">
            Turning a tool off hides it from this tenant&apos;s user connectors and Home chat.
            Library tools themselves are managed by the super admin.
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

      {isLoading ? (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {[...Array(9)].map((_, index) => (
            <div
              key={index}
              className="h-28 animate-pulse rounded-lg border border-line bg-sunken"
            />
          ))}
        </div>
      ) : isError ? (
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
            <TenantToolCard
              key={tool.id}
              tool={tool}
              canToggle={canToggle}
              isPending={isPending}
              onToggle={(isEnabled) => tool.id && toggle({ id: tool.id, isEnabled })}
            />
          ))}
        </div>
      )}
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
      <ToolIcon name={tool.name} iconUrl={tool.iconUrl} className="mt-0.5 size-8" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-ink">{tool.name}</p>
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
        aria-label={`Make ${tool.name} available to this tenant`}
        checked={Boolean(tool.isActive) && !isHardDisabled}
        disabled={!canToggle || isHardDisabled || isPending}
        onCheckedChange={onToggle}
      />
    </div>
  );
};
