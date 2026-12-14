import { Switch } from "@avplatform/ui";
import { toast } from "@avplatform/ui/sonner";
import { ArrowsClockwiseIcon, GearIcon, PlusIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";

import { useOAuthConnect } from "../../../vault-credentials/vault-credential-config/hooks/useOAuthConnect";
import {
  addConnector,
  attachConnectorCredential,
  createPersonalConnectLink,
  createPersonalCredential,
  getPersonalOAuthStatus,
  removeConnector,
  updateConnectorActions,
} from "../../apis/tools.apis";
import { type ConnectorActionDto, type ConnectorToolDto } from "../../dtos/connector-tool.dto";
import { CONNECTORS_QUERY_KEY, useConnectors } from "../../hooks/useConnectors.hook";
import { ToolIcon } from "../ToolIcon";
import { ConnectorActionsDialog } from "./ConnectorActionsDialog";
import { ConnectorConnectDialog } from "./ConnectorConnectDialog";
import { ConnectorSelectCredentialDialog } from "./ConnectorSelectCredentialDialog";

type DialogState =
  | { kind: "connect"; connector: ConnectorToolDto }
  | { kind: "actions"; connector: ConnectorToolDto }
  | { kind: "select"; connector: ConnectorToolDto }
  | null;

/** True when the tool can only be connected through a tenant OAuth app. */
const needsAdminOAuthApp = (connector: ConnectorToolDto) =>
  connector.supportsOAuth && !connector.supportsApiKey && !connector.tenantOAuthAppConfigured;

const ConnectorCard = ({
  connector,
  isBusy,
  onAdd,
  onRemove,
  onConnect,
  onSelectExisting,
  onActions,
  onReconnect,
}: {
  connector: ConnectorToolDto;
  isBusy: boolean;
  onAdd: () => void;
  onRemove: () => void;
  onConnect: () => void;
  onSelectExisting: () => void;
  onActions: () => void;
  onReconnect: () => void;
}) => {
  const isConnected = Boolean(connector.credentialId);
  const canReconnect = isConnected && connector.isPersonalCredential && connector.supportsOAuth;

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface px-4 py-3.5">
      <div className="flex items-start gap-3">
        <ToolIcon
          name={connector.name}
          iconUrl={connector.iconUrl ?? undefined}
          className="mt-0.5 size-8"
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="truncate text-sm font-medium text-ink">{connector.name}</p>
            <span
              className={
                isConnected
                  ? "rounded-full border border-ok/30 bg-ok/10 px-2 py-0.5 text-[11px] font-medium text-ok"
                  : "rounded-full border border-line bg-sunken px-2 py-0.5 text-[11px] font-medium text-muted-foreground"
              }
            >
              {isConnected ? "Connected" : connector.isAdded ? "Needs connection" : "Not added"}
            </span>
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
        {!connector.isAdded ? (
          <button
            type="button"
            disabled={isBusy}
            onClick={onAdd}
            className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-[12.5px] font-semibold text-primary-foreground transition-colors hover:bg-primary-hover disabled:opacity-60"
          >
            <PlusIcon className="size-3.5" />
            Add to my connectors
          </button>
        ) : (
          <>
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
                className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-[12.5px] font-semibold text-primary-foreground transition-colors hover:bg-primary-hover disabled:opacity-60"
              >
                Connect
              </button>
            )}
            {connector.credentialType && (
              <button
                type="button"
                disabled={isBusy}
                onClick={onSelectExisting}
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
              >
                Select existing
              </button>
            )}
            {isConnected && (
              <>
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
                  onClick={onActions}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-3 text-[12.5px] font-medium text-ink-2 transition-colors hover:bg-hover disabled:opacity-60"
                >
                  <GearIcon className="size-3.5" />
                  Actions
                </button>
              </>
            )}
            <button
              type="button"
              disabled={isBusy}
              onClick={onRemove}
              className="ml-auto inline-flex h-8 items-center gap-1 rounded-md px-2 text-[12.5px] text-muted-foreground transition-colors hover:text-bad disabled:opacity-60"
            >
              Remove
            </button>
          </>
        )}
      </div>
    </div>
  );
};

/**
 * The My connectors tab: every library tool the tenant switched on plus every
 * custom tool the user can use. Adding puts a tool in the user's catalog;
 * connecting attaches a credential only that user can see.
 */
export const ConnectorsPanel = () => {
  const { data, isLoading, isError, refresh, reportError } = useConnectors();
  const queryClient = useQueryClient();
  const { openOAuthPopup, navigateOAuthPopup, pollOAuthStatus } =
    useOAuthConnect(getPersonalOAuthStatus);
  const [dialog, setDialog] = useState<DialogState>(null);
  const [busyToolId, setBusyToolId] = useState<string | null>(null);
  const [showOnlyAdded, setShowOnlyAdded] = useState(false);

  const connectors = useMemo(() => {
    const rows = data?.data ?? [];
    return showOnlyAdded ? rows.filter((connector) => connector.isAdded) : rows;
  }, [data, showOnlyAdded]);

  const withBusy = useCallback(
    async (toolId: string, action: () => Promise<void>) => {
      setBusyToolId(toolId);
      try {
        await action();
        refresh();
      } catch (error) {
        reportError(error);
      } finally {
        setBusyToolId(null);
      }
    },
    [refresh, reportError],
  );

  const addMutation = useMutation({
    mutationFn: (connector: ConnectorToolDto) =>
      addConnector(
        connector.type === "Platform"
          ? { platformToolId: connector.toolId }
          : { toolId: connector.toolId },
      ),
  });
  const removeMutation = useMutation({
    mutationFn: (userToolId: string) => removeConnector(userToolId),
  });
  const attachMutation = useMutation({
    mutationFn: ({ userToolId, credentialId }: { userToolId: string; credentialId: string }) =>
      attachConnectorCredential(userToolId, credentialId),
  });
  const actionsMutation = useMutation({
    mutationFn: ({ userToolId, actions }: { userToolId: string; actions: ConnectorActionDto[] }) =>
      updateConnectorActions(userToolId, actions),
  });

  const startOAuth = async (connector: ConnectorToolDto) => {
    if (!connector.userToolId || !connector.credentialType) {
      throw new Error("Add the connector before connecting it.");
    }
    const popup = openOAuthPopup();
    const created = await createPersonalCredential({
      name: `${connector.name} personal`,
      type: connector.credentialType,
    });
    const credential = created.data;
    if (!credential?.id || !credential.oauthConnectUrl) {
      popup?.close();
      throw new Error("The OAuth connect link could not be created.");
    }

    navigateOAuthPopup(popup, credential.oauthConnectUrl);
    const connected = await pollOAuthStatus(credential.id, popup);
    if (!connected) throw new Error("OAuth consent was not completed.");

    await attachConnectorCredential(connector.userToolId, credential.id);
    await queryClient.invalidateQueries({ queryKey: CONNECTORS_QUERY_KEY });
    refresh();
    toast.success(`${connector.name} connected`);
  };

  const saveKey = async (
    connector: ConnectorToolDto,
    name: string,
    credentialData: Record<string, unknown>,
  ) => {
    if (!connector.userToolId || !connector.credentialType) {
      throw new Error("Add the connector before connecting it.");
    }
    const created = await createPersonalCredential({
      name,
      type: connector.credentialType,
      data: credentialData,
    });
    if (!created.data?.id) throw new Error("The credential could not be created.");
    await attachConnectorCredential(connector.userToolId, created.data.id);
    await queryClient.invalidateQueries({ queryKey: CONNECTORS_QUERY_KEY });
    refresh();
    toast.success(`${connector.name} connected`);
  };

  const reconnect = async (connector: ConnectorToolDto) => {
    if (!connector.credentialId) return;
    const popup = openOAuthPopup();
    const link = await createPersonalConnectLink(connector.credentialId);
    if (!link.data?.connectUrl) {
      popup?.close();
      throw new Error("The OAuth connect link could not be created.");
    }
    navigateOAuthPopup(popup, link.data.connectUrl);
    const connected = await pollOAuthStatus(connector.credentialId, popup);
    if (!connected) throw new Error("OAuth consent was not completed.");
    refresh();
    toast.success(`${connector.name} reconnected`);
  };

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {[...Array(6)].map((_, index) => (
          <div key={index} className="h-36 animate-pulse rounded-lg border border-line bg-sunken" />
        ))}
      </div>
    );
  }

  if (isError) {
    return (
      <p
        role="alert"
        className="rounded-lg border border-bad/30 bg-bad/5 px-4 py-3 text-sm text-bad"
      >
        Connectors could not be loaded. Refresh the page to try again.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-2xl text-[12.5px] leading-5 text-muted-foreground">
          Add a tool, connect your own account, and use it from Home chat. Only you can see or use
          your personal connections.
        </p>
        <label className="flex items-center gap-2 text-[12.5px] text-ink-2">
          <Switch
            aria-label="Show only my connectors"
            checked={showOnlyAdded}
            onCheckedChange={setShowOnlyAdded}
          />
          Only mine
        </label>
      </div>

      {connectors.length === 0 ? (
        <p className="rounded-lg border border-line bg-surface px-4 py-8 text-center text-sm text-muted-foreground">
          {showOnlyAdded
            ? "You have not added any connectors yet."
            : "No tools are available. Ask your admin to switch one on in Tools → Library."}
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {connectors.map((connector) => (
            <ConnectorCard
              key={`${connector.type}-${connector.toolId}`}
              connector={connector}
              isBusy={busyToolId === connector.toolId}
              onAdd={() =>
                void withBusy(connector.toolId, async () => {
                  await addMutation.mutateAsync(connector);
                  toast.success(`${connector.name} added`);
                })
              }
              onRemove={() =>
                void withBusy(connector.toolId, async () => {
                  if (!connector.userToolId) return;
                  await removeMutation.mutateAsync(connector.userToolId);
                  toast.success(`${connector.name} removed. Its credential is kept.`);
                })
              }
              onConnect={() => setDialog({ kind: "connect", connector })}
              onSelectExisting={() => setDialog({ kind: "select", connector })}
              onActions={() => setDialog({ kind: "actions", connector })}
              onReconnect={() => void withBusy(connector.toolId, () => reconnect(connector))}
            />
          ))}
        </div>
      )}

      {dialog?.kind === "connect" && (
        <ConnectorConnectDialog
          connector={dialog.connector}
          onOAuthConnect={() => startOAuth(dialog.connector)}
          onKeyConnect={(name, credentialData) => saveKey(dialog.connector, name, credentialData)}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "select" && (
        <ConnectorSelectCredentialDialog
          connector={dialog.connector}
          onAttach={async (credentialId) => {
            if (!dialog.connector.userToolId) throw new Error("Connector not found.");
            await attachMutation.mutateAsync({
              userToolId: dialog.connector.userToolId,
              credentialId,
            });
            refresh();
            toast.success("Credential attached");
          }}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "actions" && (
        <ConnectorActionsDialog
          connector={dialog.connector}
          onSave={async (actions) => {
            if (!dialog.connector.userToolId) throw new Error("Connector not found.");
            await actionsMutation.mutateAsync({
              userToolId: dialog.connector.userToolId,
              actions,
            });
            refresh();
            toast.success("Actions saved");
          }}
          onClose={() => setDialog(null)}
        />
      )}
    </div>
  );
};
