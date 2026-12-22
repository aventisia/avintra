import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";

import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getPublishFlowVersions } from "../apis/agent-table.apis";
import {
  type ManagerAgentOption,
  filterManagerAgentOptions,
  getStaleManagerIds,
  getVoiceAgentOptions,
} from "../utils/voice-handover.util";

const MANAGER_AGENTS_QUERY_KEY = "manager-agents";
const MANAGER_AGENTS_STALE_TIME = 60_000;
const getManagerAgents = () => getPublishFlowVersions(true);

/** Loads the current space's Voice agent options, including accessible unpublished agents. */
export const useManagerAgentCatalog = (enabled = true) => {
  const currentFlowId = useCurrentFlowStore((state) => state.currentFlow.id);
  const currentSpaceId = useCurrentFlowStore((state) => state.currentFlow.spaceId);
  const queryKey = useMemo(
    () => [MANAGER_AGENTS_QUERY_KEY, currentSpaceId ?? "central"],
    [currentSpaceId],
  );
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey,
    queryFn: getManagerAgents,
    staleTime: MANAGER_AGENTS_STALE_TIME,
    enabled,
  });

  return { agents: data, currentFlowId, queryKey, isLoading, isError, refetch };
};

/** Resolves the selected manager labels and searches Voice agents for the current flow. */
export const useManagerAgentOptions = (targets: string[]) => {
  const queryClient = useQueryClient();
  const { agents, currentFlowId, queryKey, isLoading, isError } = useManagerAgentCatalog();

  const options = getVoiceAgentOptions(agents, currentFlowId);
  const staleManagerIds = isLoading || isError ? [] : getStaleManagerIds(options, targets);

  const searchOptions = useCallback(
    async (query: string, exclude: string): Promise<ManagerAgentOption[]> => {
      const loadedAgents = await queryClient.ensureQueryData({
        queryKey,
        queryFn: getManagerAgents,
        staleTime: MANAGER_AGENTS_STALE_TIME,
      });
      const excluded = new Set(exclude.split("|").filter(Boolean));
      return filterManagerAgentOptions(
        getVoiceAgentOptions(loadedAgents, currentFlowId),
        query,
      ).filter((option) => !excluded.has(option.id));
    },
    [currentFlowId, queryClient, queryKey],
  );

  return { options, staleManagerIds, isError, isLoading, searchOptions };
};
