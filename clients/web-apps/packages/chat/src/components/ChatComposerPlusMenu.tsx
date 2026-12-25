import { ComposerPrimitive } from "@assistant-ui/react";
import { Switch } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import { Popover, PopoverContent, PopoverTrigger } from "@avplatform/ui/popover";
import { PaperclipIcon, PlugIcon, PlusIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useState } from "react";

import { CHAT_ATTACHMENT_LIMIT } from "../utils/chat-attachment-adapter.util";
import { ChatIconButton } from "./ChatIconButton";

/** One tool from the user's connector catalog, as the composer menu lists it. */
export type ChatConnectorItem = {
  /** Catalog entry id used for this chat's toggle. */
  id: string;
  name: string;
  description?: string;
  /** Brand icon path resolved by the server. */
  icon?: string;
  iconUrl?: string;
  /** Whether the connector is ready to use (a credential is attached or none is needed). */
  isConnected: boolean;
  /** No tenant OAuth app exists, so the tool cannot be connected yet. */
  isWaitingForAdmin?: boolean;
  /** The per-chat switch; connected tools default on. */
  isSwitchedOn: boolean;
  onToggle: (switchedOn: boolean) => void;
  onConnect?: () => void;
  onManage?: () => void;
  /** Replace the stored API key or bot token for a connected key connector. */
  onReplaceKey?: () => void;
  /** Remove the stored API key or bot token for a connected key connector. */
  onRemoveKey?: () => void;
};

export type ChatComposerPlusMenuProps = {
  /** Connector catalog; when undefined the connectors section is hidden. */
  connectors?: readonly ChatConnectorItem[];
  isConnectorsLoading?: boolean;
};

const CONNECTOR_ICON_CLASS = "size-5 shrink-0 object-contain text-muted-foreground";

const PlusConnectorIcon = ({ connector }: { connector: ChatConnectorItem }) => {
  const basePath = import.meta.env.VITE_WORKSPACE_PATH?.replace(/\/$/, "") || "";
  const [failed, setFailed] = useState(false);
  const remoteSrc = connector.iconUrl?.trim();
  const src = remoteSrc || (connector.icon ? `${basePath}${connector.icon}` : "");
  if (!src || failed) return <PlugIcon className={CONNECTOR_ICON_CLASS} />;
  return (
    <img
      src={src}
      alt=""
      className={cn(
        CONNECTOR_ICON_CLASS,
        !remoteSrc && "dark:rounded-[3px] dark:bg-white dark:p-0.5",
      )}
      onError={() => setFailed(true)}
    />
  );
};

/**
 * ChatGPT-style `+` menu for the composer: file upload plus the connector
 * catalog with its per-chat switches in one popover.
 */
export const ChatComposerPlusMenu = ({
  connectors,
  isConnectorsLoading = false,
}: ChatComposerPlusMenuProps) => {
  const [isOpen, setIsOpen] = useState(false);
  const connectedCount =
    connectors?.filter((connector) => connector.isConnected && connector.isSwitchedOn).length ?? 0;
  const manageConnectors = connectors?.find((connector) => connector.onManage)?.onManage;

  return (
    <Popover open={isOpen} onOpenChange={setIsOpen}>
      <PopoverTrigger asChild>
        <ChatIconButton
          label="Add files and connectors"
          aria-expanded={isOpen}
          aria-pressed={connectedCount > 0}
          className={cn("relative size-9 rounded-lg", connectedCount > 0 && "bg-hover text-ink")}
        >
          <PlusIcon weight="bold" />
          {connectedCount > 0 && (
            <span
              aria-hidden
              className="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-primary"
            />
          )}
        </ChatIconButton>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        side="top"
        sideOffset={8}
        aria-label="Add to message"
        className="w-[min(22rem,calc(100vw-2rem))] p-1.5"
      >
        <ComposerPrimitive.AddAttachment asChild>
          <button
            type="button"
            onClick={() => setIsOpen(false)}
            className="flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary-text [&_svg]:size-4">
              <PaperclipIcon />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium text-ink">Add photos &amp; files</span>
              <span className="block truncate text-xs text-muted-foreground">
                Images, PDFs, docs, sheets &bull; up to {CHAT_ATTACHMENT_LIMIT} files, 10 MB each
              </span>
            </span>
          </button>
        </ComposerPrimitive.AddAttachment>

        {connectors !== undefined && (
          <>
            <div className="mx-2.5 mb-1 mt-2 border-t border-line" role="separator" />
            <div className="flex items-center justify-between px-2.5 pb-1 pt-1">
              <p className="text-xs font-medium text-muted-foreground">
                Connectors
                {connectedCount > 0 && (
                  <span className="ml-1.5 rounded-full bg-hover px-1.5 py-0.5 text-[11px] text-ink-2">
                    {connectedCount} on
                  </span>
                )}
              </p>
              {manageConnectors && (
                <button
                  type="button"
                  onClick={() => {
                    setIsOpen(false);
                    manageConnectors();
                  }}
                  className="text-xs font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                >
                  Manage
                </button>
              )}
            </div>
            {isConnectorsLoading ? (
              <p className="px-2.5 py-3 text-sm text-muted-foreground">Loading connectors…</p>
            ) : connectors.length === 0 ? (
              <p className="px-2.5 py-3 text-sm text-muted-foreground">
                No connectors yet. Add one to reach your own apps from chat.
              </p>
            ) : (
              <ul className="max-h-64 overflow-y-auto">
                {connectors.map((connector) => (
                  <li
                    key={connector.id}
                    className="flex items-center gap-3 rounded-lg px-2.5 py-2 hover:bg-hover"
                  >
                    <PlusConnectorIcon connector={connector} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-ink">{connector.name}</p>
                      {connector.isConnected ? (
                        <p className="truncate text-xs text-muted-foreground">
                          {connector.description || "Connected"}
                        </p>
                      ) : connector.isWaitingForAdmin ? (
                        <p className="flex items-center gap-1 text-xs text-warn">
                          <WarningCircleIcon className="size-3.5 shrink-0" />
                          <span className="truncate">
                            Ask your admin to set up {connector.name}
                          </span>
                        </p>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            setIsOpen(false);
                            connector.onConnect?.();
                          }}
                          className="text-xs font-medium text-primary hover:underline"
                        >
                          Connect
                        </button>
                      )}
                      {connector.isConnected &&
                        (connector.onReplaceKey || connector.onRemoveKey) && (
                          <div className="mt-0.5 flex flex-wrap items-center gap-x-3">
                            {connector.onReplaceKey && (
                              <button
                                type="button"
                                onClick={() => {
                                  setIsOpen(false);
                                  connector.onReplaceKey?.();
                                }}
                                className="text-xs font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                              >
                                Replace key
                              </button>
                            )}
                            {connector.onRemoveKey && (
                              <button
                                type="button"
                                onClick={() => connector.onRemoveKey?.()}
                                className="text-xs font-medium text-muted-foreground hover:text-bad focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                              >
                                Remove key
                              </button>
                            )}
                          </div>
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
          </>
        )}
      </PopoverContent>
    </Popover>
  );
};
