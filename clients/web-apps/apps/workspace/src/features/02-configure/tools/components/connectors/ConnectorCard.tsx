import { ArrowsClockwiseIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { NavLink } from "react-router-dom";

import { type ConnectorToolDto } from "../../dtos/connector-tool.dto";
import { ComponentTypeEnum } from "../../enums/component-type-enum";
import { needsAdminOAuthApp } from "../../utils/connector-admin-app.util";
import { isConnectorReady } from "../../utils/connector-readiness.util";
import { getToolDetailsPath } from "../../utils/tool-details-path.util";
import { ToolIcon } from "../ToolIcon";

type ConnectorCardProps = {
  connector: ConnectorToolDto;
  isBusy: boolean;
  onRemove: () => void;
  onConnect: () => void;
  onReconnect: () => void;
};

/** One connector with its connection state and the actions that state allows. */
export const ConnectorCard = ({
  connector,
  isBusy,
  onRemove,
  onConnect,
  onReconnect,
}: ConnectorCardProps) => {
  const isConnected = isConnectorReady(connector);
  const canReconnect =
    Boolean(connector.credentialId) && connector.isPersonalCredential && connector.supportsOAuth;

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface px-4 py-3.5">
      <div className="flex items-start gap-3">
        <ToolIcon
          name={connector.name}
          iconUrl={connector.iconUrl ?? undefined}
          className="mt-0.5 size-8"
          backdropPaddingClassName="dark:p-1"
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <NavLink
              to={getToolDetailsPath(
                connector.toolId,
                connector.name,
                connector.type === ComponentTypeEnum.Platform,
              )}
              className="truncate text-sm font-medium text-ink hover:underline"
            >
              {connector.name}
            </NavLink>
            {isConnected && (
              <span className="rounded-full border border-ok/30 bg-ok/10 px-2 py-0.5 text-[11px] font-medium text-ok">
                Connected
              </span>
            )}
          </div>
          <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">
            {connector.description || "Use this tool in Home chat."}
          </p>
          {isConnected && connector.credentialName && (
            <p className="mt-1 truncate text-[11.5px] text-muted-foreground">
              {connector.credentialName}
              {connector.isPersonalCredential ? " · personal" : " · shared"}
            </p>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {!isConnected && needsAdminOAuthApp(connector) && (
          <p className="flex items-center gap-1.5 text-[12px] font-medium text-warn">
            <WarningCircleIcon className="size-4 shrink-0" />
            Ask your admin to set up {connector.name}
          </p>
        )}
        {!isConnected && !needsAdminOAuthApp(connector) && (
          <button
            type="button"
            disabled={isBusy}
            onClick={onConnect}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
          >
            Connect
          </button>
        )}
        {isConnected && connector.credentialType && (
          <button
            type="button"
            disabled={isBusy}
            onClick={onConnect}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
          >
            Change credential
          </button>
        )}
        {canReconnect && (
          <button
            type="button"
            disabled={isBusy}
            onClick={onReconnect}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
          >
            <ArrowsClockwiseIcon className="size-3.5" />
            Reconnect
          </button>
        )}
        <button
          type="button"
          disabled={isBusy}
          onClick={onRemove}
          className="ml-auto inline-flex h-8 items-center gap-1 rounded-md px-2 text-[12.5px] text-muted-foreground transition-colors hover:text-bad disabled:opacity-60"
        >
          Remove
        </button>
      </div>
    </div>
  );
};
