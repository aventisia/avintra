import { cn } from "@avplatform/ui/lib";
import { WarningCircleIcon } from "@phosphor-icons/react";
import { NavLink } from "react-router-dom";

import { type ConnectorToolDto } from "../dtos/connector-tool.dto";
import { type ToolDto } from "../dtos/tool.dto";
import { needsAdminOAuthApp } from "../utils/connector-admin-app.util";
import { isConnectorReady } from "../utils/connector-readiness.util";
import { getToolDetailsPath } from "../utils/tool-details-path.util";
import { ToolIcon } from "./ToolIcon";

type LibraryToolCardProps = {
  tool: ToolDto;
  /** The user's catalog entry for this tool, when the catalog knows it. */
  entry?: ConnectorToolDto;
  isBusy: boolean;
  onAdd: () => void;
  onConnect: () => void;
  onRemove: () => void;
};

/**
 * One tenant-enabled library tool: Add puts it in the catalog (Home list),
 * Connect attaches the credential, Remove from catalog drops it from the catalog.
 * Tools the tenant switched off render muted without an action; connected
 * tools are managed from the Connected section above.
 */
export const LibraryToolCard = ({
  tool,
  entry,
  isBusy,
  onAdd,
  onConnect,
  onRemove,
}: LibraryToolCardProps) => {
  const toolId = tool.id ?? "";
  const isAdded = Boolean(entry?.isAdded);
  const isConnected = isConnectorReady(entry);
  const isPending = isAdded && !isConnected;
  const tenantOn = tool.isActive && !tool.isDisabled;
  const needsAdmin = Boolean(entry && needsAdminOAuthApp(entry) && !isConnected);

  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-lg border bg-surface px-4 py-3.5",
        tenantOn ? "border-line" : "border-line/70 bg-sunken/40",
      )}
    >
      <div className="flex items-start gap-3">
        <ToolIcon
          name={tool.name}
          iconUrl={tool.iconUrl}
          className={cn("mt-0.5 size-8", !tenantOn && "opacity-50")}
          backdropPaddingClassName="dark:p-1"
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <NavLink
              to={getToolDetailsPath(toolId, tool.name, true)}
              className="truncate text-sm font-medium text-ink hover:underline"
            >
              {tool.name}
            </NavLink>
            <span
              className={cn(
                "rounded-full border px-2 py-0.5 text-[11px] font-medium",
                isConnected
                  ? "border-ok/30 bg-ok/10 text-ok"
                  : tenantOn
                    ? "border-line bg-sunken text-muted-foreground"
                    : "border-line bg-sunken text-muted-foreground opacity-70",
              )}
            >
              {isConnected ? "Connected" : isPending ? "Added" : tenantOn ? "Available" : "Off"}
            </span>
          </div>
          <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">
            {tool.description || "Use this tool in Home chat."}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {!tenantOn ? (
          <p className="text-[12px] text-muted-foreground">
            Switched off for this tenant. An admin can switch it on in the tenant Tool library.
          </p>
        ) : isConnected ? (
          <p className="text-[12px] text-muted-foreground">
            Connected{entry?.credentialName ? ` with ${entry.credentialName}` : ""}. Manage it in
            Connected above.
          </p>
        ) : isPending ? (
          needsAdmin ? (
            <div className="flex flex-wrap items-center gap-2">
              <p className="flex min-w-0 flex-1 items-center gap-1.5 text-[12px] font-medium text-warn">
                <WarningCircleIcon className="size-4 shrink-0" />
                Ask your admin to set up {tool.name}
              </p>
              <button
                type="button"
                disabled={isBusy}
                onClick={onRemove}
                className="inline-flex h-8 items-center gap-1 rounded-md px-2 text-[12.5px] text-muted-foreground transition-colors hover:text-bad disabled:opacity-60"
              >
                Remove
              </button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={isBusy}
                onClick={onConnect}
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
              >
                Connect
              </button>
              <button
                type="button"
                disabled={isBusy}
                onClick={onRemove}
                className="inline-flex h-8 items-center gap-1 rounded-md px-2 text-[12.5px] text-muted-foreground transition-colors hover:text-bad disabled:opacity-60"
              >
                Remove
              </button>
            </div>
          )
        ) : needsAdmin ? (
          <div className="flex flex-wrap items-center gap-2">
            <p className="flex min-w-0 flex-1 items-center gap-1.5 text-[12px] font-medium text-warn">
              <WarningCircleIcon className="size-4 shrink-0" />
              Ask your admin to set up {tool.name}
            </p>
            <button
              type="button"
              disabled={isBusy}
              onClick={onAdd}
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
            >
              Add
            </button>
          </div>
        ) : (
          <button
            type="button"
            disabled={isBusy}
            onClick={onAdd}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
          >
            Add
          </button>
        )}
      </div>
    </div>
  );
};
