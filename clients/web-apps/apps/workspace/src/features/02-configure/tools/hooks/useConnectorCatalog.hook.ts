import { toast } from "@avplatform/ui/sonner";
import { useMutation } from "@tanstack/react-query";
import { useCallback, useState } from "react";

import { useOAuthConnect } from "../../vault-credentials/vault-credential-config/hooks/useOAuthConnect";
import {
  addConnector,
  connectConnector,
  disconnectConnector,
  getConnectorConnection,
  removeConnector,
  updateConnectorActions,
} from "../apis/tools.apis";
import { type ConnectorActionDto, type ConnectorToolDto } from "../dtos/connector-tool.dto";
import { useConnectors } from "./useConnectors.hook";

export type ConnectorDialogState = { kind: "connect"; connector: ConnectorToolDto } | null;

/**
 * Owns the user's connector catalog: the entry list, add/remove/reconnect,
 * the connect dialog, and the OAuth and key flows behind it.
 */
export const useConnectorCatalog = (enabled = true) => {
  const { data, isLoading, isError, refresh, reportError } = useConnectors(enabled);
  const { openOAuthPopup, navigateOAuthPopup, pollOAuthStatus } =
    useOAuthConnect(getConnectorConnection);
  const [dialog, setDialog] = useState<ConnectorDialogState>(null);
  const [busyToolId, setBusyToolId] = useState<string | null>(null);

  const withBusy = useCallback(
    async <T>(toolId: string, action: () => Promise<T>): Promise<T | undefined> => {
      setBusyToolId(toolId);
      try {
        const result = await action();
        refresh();
        return result;
      } catch (error) {
        reportError(error);
        return undefined;
      } finally {
        setBusyToolId(null);
      }
    },
    [refresh, reportError],
  );

  const addMutation = useMutation({
    mutationFn: (connector: Pick<ConnectorToolDto, "toolId" | "type">) =>
      addConnector(
        connector.type === "Platform"
          ? { platformToolId: connector.toolId }
          : { toolId: connector.toolId },
      ),
  });
  const removeMutation = useMutation({
    mutationFn: (userToolId: string) => removeConnector(userToolId),
  });
  const actionsMutation = useMutation({
    mutationFn: ({ userToolId, actions }: { userToolId: string; actions: ConnectorActionDto[] }) =>
      updateConnectorActions(userToolId, actions),
  });

  const getTarget = (connector: ConnectorToolDto) =>
    connector.type === "Platform"
      ? { platformToolId: connector.toolId }
      : { toolId: connector.toolId };

  const startOAuth = async (connector: ConnectorToolDto) => {
    const popup = openOAuthPopup();
    try {
      const result = await connectConnector({ ...getTarget(connector), method: "oauth_2" });
      const connection = result.data;
      if (!connection?.userToolId || !connection.connectUrl) {
        throw new Error("The OAuth connect link could not be created.");
      }

      const oauthPopup = navigateOAuthPopup(popup, connection.connectUrl);
      const connected = await pollOAuthStatus(connection.userToolId, oauthPopup, {
        matchCallbackCredentialId: false,
        awaitConnectionConfirmation: true,
        failOnConnectionError: true,
      });
      if (!connected) throw new Error("OAuth consent was not completed.");

      await getConnectorConnection(connection.userToolId);
      refresh();
      toast.success(`${connector.name} connected`);
    } catch (error) {
      popup?.close();
      throw error;
    }
  };

  const saveKey = async (connector: ConnectorToolDto, data: Record<string, unknown>) => {
    const result = await connectConnector({ ...getTarget(connector), method: "api_key", data });
    if (result.statusCode < 200 || result.statusCode >= 300) {
      throw new Error(result.message || "The connector could not be connected.");
    }
    refresh();
    toast.success(`${connector.name} connected`);
  };

  const connectWithoutCredential = async (connector: ConnectorToolDto) => {
    const result = await connectConnector({ ...getTarget(connector), method: "none" });
    if (result.statusCode < 200 || result.statusCode >= 300) {
      throw new Error(result.message || "The connector could not be connected.");
    }
    refresh();
    toast.success(`${connector.name} connected`);
  };

  const reconnect = async (connector: ConnectorToolDto) => {
    const popup = openOAuthPopup();
    try {
      const result = await connectConnector({ ...getTarget(connector), method: "oauth_2" });
      const connection = result.data;
      if (!connection?.userToolId || !connection.connectUrl) {
        throw new Error("The OAuth connect link could not be created.");
      }
      const oauthPopup = navigateOAuthPopup(popup, connection.connectUrl);
      const connected = await pollOAuthStatus(connection.userToolId, oauthPopup, {
        matchCallbackCredentialId: false,
        awaitConnectionConfirmation: true,
        failOnConnectionError: true,
      });
      if (!connected) throw new Error("OAuth consent was not completed.");
      await getConnectorConnection(connection.userToolId);
      refresh();
      toast.success(`${connector.name} reconnected`);
    } catch (error) {
      popup?.close();
      throw error;
    }
  };

  const addToCatalog = (
    connector: Pick<ConnectorToolDto, "toolId" | "type" | "name">,
  ): Promise<ConnectorToolDto | null> =>
    withBusy(connector.toolId, async () => {
      const added = await addMutation.mutateAsync(connector);
      toast.success(`${connector.name} added`);
      return added.data ?? null;
    }).then((added) => added ?? null);

  const removeFromCatalog = (connector: ConnectorToolDto): Promise<void> =>
    withBusy(connector.toolId, async () => {
      if (!connector.userToolId) return;
      await removeMutation.mutateAsync(connector.userToolId);
      toast.success(`${connector.name} removed. Its credential is kept.`);
    }).then(() => undefined);

  const reconnectCatalog = (connector: ConnectorToolDto): Promise<void> =>
    withBusy(connector.toolId, () => reconnect(connector)).then(() => undefined);

  const disconnect = (connector: ConnectorToolDto): Promise<void> =>
    withBusy(connector.toolId, async () => {
      if (!connector.userToolId) return;
      await disconnectConnector(connector.userToolId);
      toast.success(`${connector.name} disconnected`);
    }).then(() => undefined);

  const saveActions = async (userToolId: string, actions: ConnectorActionDto[]) => {
    await actionsMutation.mutateAsync({ userToolId, actions });
    refresh();
    toast.success("Actions saved");
  };

  return {
    connectors: data?.data ?? [],
    isLoading,
    isError,
    busyToolId,
    dialog,
    setDialog,
    addToCatalog,
    removeFromCatalog,
    reconnectCatalog,
    disconnect,
    startOAuth,
    saveKey,
    connectWithoutCredential,
    saveActions,
  };
};
