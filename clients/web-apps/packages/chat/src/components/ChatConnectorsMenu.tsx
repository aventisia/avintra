import { Switch } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import { Popover, PopoverContent, PopoverTrigger } from "@avplatform/ui/popover";
import { PlugIcon, PlusIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useState } from "react";

/** One tool from the user's connector catalog, as the composer menu lists it. */
export type ChatConnectorItem = {
  /** Catalog entry id used for this chat's toggle. */
  id: string;
  name: string;
  description?: string;
  /** Brand icon path resolved by the server. */
  icon?: string;
  iconUrl?: string;
  /** Whether a credential is attached. */
  isConnected: boolean;
  /** No tenant OAuth app exists, so the tool cannot be connected yet. */
  isWaitingForAdmin?: boolean;
  /** The per-chat switch; connected tools default on. */
  isSwitchedOn: boolean;
  onToggle: (switchedOn: boolean) => void;
  onConnect?: () => void;
  onManage?: () => void;
};

type ChatConnectorsMenuProps = {
  connectors: readonly ChatConnectorItem[];
  isLoading?: boolean;
};

const CONNECTOR_ICON_CLASS = "size-5 shrink-0 object-contain text-muted-foreground";

const ConnectorIcon = ({ connector }: { connector: ChatConnectorItem }) => {
  const basePath = import.meta.env.VITE_WORKSPACE_PATH?.replace(/\/$/, "") || "";
  const [failed, setFailed] = useState(false);
  const src = connector.iconUrl?.trim() || (connector.icon ? `${basePath}${connector.icon}` : "");
  if (!src || failed) return <PlugIcon className={CONNECTOR_ICON_CLASS} />;
  return <img src={src} alt="" className={CONNECTOR_ICON_CLASS} onError={() => setFailed(true)} />;
};

/**
 * Composer chip listing the user's connector catalog. Each connected tool has a
 * per-chat switch, unconnected tools offer Connect, and the footer opens the
 * catalog page.
 */
export const ChatConnectorsMenu = ({ connectors, isLoading = false }: ChatConnectorsMenuProps) => {
  const [isOpen, setIsOpen] = useState(false);
  const connectedCount = connectors.filter(
    (connector) => connector.isConnected && connector.isSwitchedOn,
  ).length;

  return (
    <Popover open={isOpen} onOpenChange={setIsOpen}>
      <PopoverTrigger
        type="button"
        aria-label="Connectors"
        aria-pressed={connectedCount > 0}
        className={cn(
          "inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-sm text-ink-2 transition-colors hover:bg-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
          connectedCount > 0 && "bg-hover text-ink",
        )}
      >
        <PlugIcon className="size-4" />
        <span className="hidden sm:inline">Connectors</span>
        {connectedCount > 0 && (
          <span className="text-xs text-muted-foreground">{connectedCount}</span>
        )}
      </PopoverTrigger>
      <PopoverContent
        align="start"
        className="w-[min(22rem,calc(100vw-2rem))] p-1.5"
        aria-label="Connectors"
      >
        <div className="px-2.5 pb-1.5 pt-1 text-xs font-medium text-muted-foreground">
          Use a tool in this chat
        </div>
        {isLoading ? (
          <p className="px-2.5 py-3 text-sm text-muted-foreground">Loading connectors…</p>
        ) : connectors.length === 0 ? (
          <p className="px-2.5 py-3 text-sm text-muted-foreground">
            No connectors yet. Add one to reach your own apps from chat.
          </p>
        ) : (
          <ul className="max-h-80 overflow-y-auto">
            {connectors.map((connector) => (
              <li
                key={connector.id}
                className="flex items-center gap-3 rounded-lg px-2.5 py-2 hover:bg-hover"
              >
                <ConnectorIcon connector={connector} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-ink">{connector.name}</p>
                  {connector.isConnected ? (
                    <p className="truncate text-xs text-muted-foreground">
                      {connector.description || "Connected"}
                    </p>
                  ) : connector.isWaitingForAdmin ? (
                    <p className="flex items-center gap-1 text-xs text-warn">
                      <WarningCircleIcon className="size-3.5 shrink-0" />
                      <span className="truncate">Ask your admin to set up {connector.name}</span>
                    </p>
                  ) : (
                    <button
                      type="button"
                      onClick={connector.onConnect}
                      className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                    >
                      <PlusIcon className="size-3.5" />
                      Connect
                    </button>
                  )}
                </div>
                {connector.isConnected && (
                  <Switch
                    aria-label={`Use ${connector.name} in this chat`}
                    checked={connector.isSwitchedOn}
                    onCheckedChange={connector.onToggle}
                  />
                )}
              </li>
            ))}
          </ul>
        )}
        {connectors.some((connector) => connector.onManage) && (
          <div className="mt-1 border-t border-line pt-1">
            <button
              type="button"
              onClick={() => {
                setIsOpen(false);
                connectors.find((connector) => connector.onManage)?.onManage?.();
              }}
              className="w-full rounded-lg px-2.5 py-2 text-left text-sm text-ink-2 hover:bg-hover"
            >
              Manage connectors
            </button>
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
};
