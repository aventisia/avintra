import { type ChatConnectorItem, type ChatMention } from "@avplatform/chat";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { PlugIcon } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  createPersonalConnectLink,
  getConnectors,
  getPersonalOAuthStatus,
} from "@/features/02-configure/tools/apis/tools.apis";
import { useOAuthConnect } from "@/features/02-configure/vault-credentials/vault-credential-config/hooks/useOAuthConnect";

export const HOME_CHAT_CONNECTORS_QUERY_KEY = ["home-chat-connectors"] as const;
export const MY_CONNECTORS_ROUTE = "/configure/tools?tab=connectors";

/**
 * The user's connector catalog for the Home composer: the per-chat switch
 * (connected tools default on), `@tool` mentions, and reconnect. The server
 * still re-checks every id on each turn.
 */
export const useHomeChatConnectors = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: HOME_CHAT_CONNECTORS_QUERY_KEY,
    queryFn: () => getConnectors(true),
    staleTime: 30_000,
  });
  const [switchedOffIds, setSwitchedOffIds] = useState<ReadonlySet<string>>(new Set());
  const { openOAuthPopup, navigateOAuthPopup, pollOAuthStatus } =
    useOAuthConnect(getPersonalOAuthStatus);

  const connectors = useMemo(
    () => (query.data?.data ?? []).filter((connector) => connector.isAdded && connector.userToolId),
    [query.data],
  );

  const openMyConnectors = useCallback(() => navigate(MY_CONNECTORS_ROUTE), [navigate]);

  const items = useMemo<ChatConnectorItem[]>(
    () =>
      connectors.map((connector) => {
        const id = connector.userToolId!;
        const isConnected = Boolean(connector.credentialId);
        return {
          id,
          name: connector.name,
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
            setSwitchedOffIds((current) => {
              const next = new Set(current);
              if (switchedOn) next.delete(id);
              else next.add(id);
              return next;
            }),
          onConnect: openMyConnectors,
          onManage: openMyConnectors,
        };
      }),
    [connectors, openMyConnectors, switchedOffIds],
  );

  const mentions = useMemo<ChatMention[]>(
    () =>
      connectors
        .filter((connector) => connector.credentialId)
        .map((connector) => ({
          id: connector.userToolId!,
          label: connector.name,
          description: `Use ${connector.name} for this message`,
          icon: PlugIcon,
          kind: "tool" as const,
        })),
    [connectors],
  );

  const getConnectorTurn = useCallback(
    (text: string) => {
      const connected = connectors.filter((connector) => connector.credentialId);
      const connectorIds = connected
        .filter((connector) => !switchedOffIds.has(connector.userToolId!))
        .map((connector) => connector.userToolId!);
      const mentionedConnectorIds = connected
        .filter((connector) => text.includes(`@${connector.name}`))
        .map((connector) => connector.userToolId!);
      if (connectorIds.length === 0 && mentionedConnectorIds.length === 0) return undefined;
      return { connectorIds, mentionedConnectorIds };
    },
    [connectors, switchedOffIds],
  );

  const reconnect = useCallback(
    async (credentialId: string) => {
      const popup = openOAuthPopup();
      try {
        const link = await createPersonalConnectLink(credentialId);
        if (!link.data?.connectUrl) {
          popup?.close();
          throw new Error("The OAuth connect link could not be created.");
        }
        navigateOAuthPopup(popup, link.data.connectUrl);
        const connected = await pollOAuthStatus(credentialId, popup);
        if (!connected) throw new Error("OAuth consent was not completed.");
        await queryClient.invalidateQueries({ queryKey: HOME_CHAT_CONNECTORS_QUERY_KEY });
        toast.success("Connection restored");
      } catch (error) {
        popup?.close();
        toast.error(getMutationErrorMessage(error) || "Reconnecting failed.");
      }
    },
    [navigateOAuthPopup, openOAuthPopup, pollOAuthStatus, queryClient],
  );

  return {
    connectors: items,
    mentions,
    getConnectorTurn,
    reconnect,
    isLoading: query.isLoading,
  };
};
