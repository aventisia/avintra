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
import { isConnectorReady } from "@/features/02-configure/tools/utils/connector-readiness.util";
import { useOAuthConnect } from "@/features/02-configure/vault-credentials/vault-credential-config/hooks/useOAuthConnect";
import { useCurrentSpaceStore } from "@/stores/current-space-store";

import { getMentionedConnectorIds } from "../utils/connector-mentions.util";

export const HOME_CHAT_CONNECTORS_QUERY_KEY = ["home-chat-connectors"] as const;
export const MY_CONNECTORS_ROUTE = "/configure/tools?tab=library";

const EMPTY_IDS: ReadonlySet<string> = new Set();

type SwitchState = { key: string; ids: ReadonlySet<string> };

/**
 * The user's connector catalog for the Home composer: the per-chat switch
 * (connected tools default on), `@tool` mentions, and reconnect. The server
 * still re-checks every id on each turn.
 */
export const useHomeChatConnectors = (threadKey?: string | number) => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const spaceId = useCurrentSpaceStore((state) => state.currentSpace?.id ?? "");
  const resetKey = `${threadKey ?? ""}|${spaceId}`;
  const query = useQuery({
    queryKey: [...HOME_CHAT_CONNECTORS_QUERY_KEY, spaceId],
    queryFn: () => getConnectors(true),
    staleTime: 30_000,
  });
  const [switchState, setSwitchState] = useState<SwitchState>(() => ({
    key: resetKey,
    ids: EMPTY_IDS,
  }));
  const switchedOffIds = switchState.key === resetKey ? switchState.ids : EMPTY_IDS;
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
        const isConnected = isConnectorReady(connector);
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
            setSwitchState((current) => {
              const base = current.key === resetKey ? current.ids : EMPTY_IDS;
              const next = new Set(base);
              if (switchedOn) next.delete(id);
              else next.add(id);
              return { key: resetKey, ids: next };
            }),
          onConnect: openMyConnectors,
          onManage: openMyConnectors,
        };
      }),
    [connectors, openMyConnectors, resetKey, switchedOffIds],
  );

  const mentions = useMemo<ChatMention[]>(
    () =>
      connectors.filter(isConnectorReady).map((connector) => ({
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
      const ready = connectors.filter(isConnectorReady);
      const connectorIds = ready
        .filter((connector) => !switchedOffIds.has(connector.userToolId!))
        .map((connector) => connector.userToolId!);
      const mentionedConnectorIds = getMentionedConnectorIds(
        text,
        ready.map((connector) => ({ id: connector.userToolId!, name: connector.name })),
      );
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
