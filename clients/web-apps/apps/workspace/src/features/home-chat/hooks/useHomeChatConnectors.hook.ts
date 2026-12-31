import { type ChatConnectorItem, type ChatMention } from "@avplatform/chat";
import { getConnectorDisplayName } from "@avplatform/ui/connector-display-name";
import { PlugIcon } from "@phosphor-icons/react";
import { useCallback, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useConnectorCatalog } from "@/features/02-configure/tools/hooks/useConnectorCatalog.hook";
import {
  isConnectorReady,
  isKeyConnector,
} from "@/features/02-configure/tools/utils/connector-readiness.util";

import { getMentionedConnectorIds } from "../utils/connector-mentions.util";

export const MY_CONNECTORS_ROUTE = "/configure/tools?tab=library";

const EMPTY_IDS: ReadonlySet<string> = new Set();

type SwitchState = { key: string; ids: ReadonlySet<string> };

/** Loads the added connector catalog and shares the connect dialog with Configure. */
export const useHomeChatConnectors = (threadKey?: string | number) => {
  const navigate = useNavigate();
  const catalog = useConnectorCatalog(true, true);
  const { setDialog, reconnectCatalog, disconnect } = catalog;
  const resetKey = `${threadKey ?? ""}`;
  const [switchState, setSwitchState] = useState<SwitchState>(() => ({
    key: resetKey,
    ids: EMPTY_IDS,
  }));
  const switchedOffIds = switchState.key === resetKey ? switchState.ids : EMPTY_IDS;
  const connectors = useMemo(
    () => catalog.connectors.filter((connector) => connector.isAdded && connector.userToolId),
    [catalog.connectors],
  );

  const openMyConnectors = useCallback(() => navigate(MY_CONNECTORS_ROUTE), [navigate]);

  const items = useMemo<ChatConnectorItem[]>(
    () =>
      connectors.map((connector) => {
        const id = connector.userToolId!;
        const isConnected = isConnectorReady(connector);
        const isKeyConnection = isConnected && isKeyConnector(connector);
        return {
          id,
          name: getConnectorDisplayName(connector.name, connector.type),
          description: connector.description ?? undefined,
          icon: connector.icon ?? undefined,
          iconUrl: connector.iconUrl ?? undefined,
          isConnected,
          isWaitingForAdmin:
            connector.supportsOAuth &&
            !connector.supportsApiKey &&
            !connector.tenantOAuthAppConfigured,
          isSwitchedOn: isConnected && !switchedOffIds.has(id),
          onToggle: (switchedOn) =>
            setSwitchState((current) => {
              const base = current.key === resetKey ? current.ids : EMPTY_IDS;
              const next = new Set(base);
              if (switchedOn) next.delete(id);
              else next.add(id);
              return { key: resetKey, ids: next };
            }),
          onConnect: () => setDialog({ kind: "connect", connector }),
          onManage: openMyConnectors,
          onReplaceKey: isKeyConnection
            ? () => setDialog({ kind: "connect", connector })
            : undefined,
          onRemoveKey: isKeyConnection
            ? () => {
                if (
                  window.confirm(
                    `Remove API key for ${getConnectorDisplayName(connector.name, connector.type)}? This deletes its personal credential.`,
                  )
                ) {
                  void disconnect(connector);
                }
              }
            : undefined,
        };
      }),
    [connectors, disconnect, openMyConnectors, resetKey, setDialog, switchedOffIds],
  );

  const mentions = useMemo<ChatMention[]>(
    () =>
      connectors.filter(isConnectorReady).map((connector) => ({
        id: connector.userToolId!,
        label: getConnectorDisplayName(connector.name, connector.type),
        description: `Use ${getConnectorDisplayName(connector.name, connector.type)} for this message`,
        icon: PlugIcon,
        kind: "tool" as const,
      })),
    [connectors],
  );

  const getConnectorTurn = useCallback(
    (text: string) => {
      const ready = connectors.filter(isConnectorReady);
      const connectorIds = ready
        .filter((connector) => !switchedOffIds.has(connector.userToolId!))
        .map((connector) => connector.userToolId!);
      const mentionedConnectorIds = getMentionedConnectorIds(
        text,
        ready.map((connector) => ({
          id: connector.userToolId!,
          name: getConnectorDisplayName(connector.name, connector.type),
        })),
      );
      if (connectorIds.length === 0 && mentionedConnectorIds.length === 0) return undefined;
      return { connectorIds, mentionedConnectorIds };
    },
    [connectors, switchedOffIds],
  );

  const reconnect = useCallback(
    (credentialId: string) => {
      const connector = connectors.find((item) => item.credentialId === credentialId);
      if (!connector) {
        openMyConnectors();
        return;
      }
      if (connector.authMethod === "oauth_2" && connector.supportsOAuth) {
        void reconnectCatalog(connector);
        return;
      }
      setDialog({ kind: "connect", connector });
    },
    [connectors, openMyConnectors, reconnectCatalog, setDialog],
  );

  return {
    connectors: items,
    mentions,
    getConnectorTurn,
    reconnect,
    isLoading: catalog.isLoading,
    catalog,
  };
};
