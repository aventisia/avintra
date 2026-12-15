import { toast } from "@avplatform/ui/sonner";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";

import { useOAuthConnect } from "../../vault-credentials/vault-credential-config/hooks/useOAuthConnect";
import {
  addConnector,
  attachConnectorCredential,
  createPersonalConnectLink,
  createPersonalCredential,
  getPersonalOAuthStatus,
  removeConnector,
  updateConnectorActions,
} from "../apis/tools.apis";
import { type ConnectorActionDto, type ConnectorToolDto } from "../dtos/connector-tool.dto";
import { CONNECTORS_QUERY_KEY, useConnectors } from "./useConnectors.hook";

export type ConnectorDialogState = { kind: "connect"; connector: ConnectorToolDto } | null;

/**
 * Owns the user's connector catalog: the entry list, add/remove/reconnect,
 * the connect dialog, and the OAuth and key flows behind it.
 */
export const useConnectorCatalog = (enabled = true) => {
  const { data, isLoading, isError, refresh, reportError } = useConnectors(enabled);
  const queryClient = useQueryClient();
  const { openOAuthPopup, navigateOAuthPopup, pollOAuthStatus } =
    useOAuthConnect(getPersonalOAuthStatus);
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

  const attachCredential = async (userToolId: string, credentialId: string) => {
    await attachMutation.mutateAsync({ userToolId, credentialId });
    refresh();
    toast.success("Credential attached");
  };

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
    startOAuth,
    saveKey,
    attachCredential,
    saveActions,
  };
};
