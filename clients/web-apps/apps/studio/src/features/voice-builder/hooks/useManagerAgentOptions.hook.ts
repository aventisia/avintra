import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";

import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getPublishFlowVersions } from "../apis/agent-table.apis";
import {
  type ManagerAgentOption,
  filterManagerAgentOptions,
  getPublishedVoiceAgentOptions,
  getStaleManagerIds,
} from "../utils/voice-handover.util";

const PUBLISHED_AGENTS_QUERY_KEY = "published-agents";
const PUBLISHED_AGENTS_STALE_TIME = 60_000;

/** Resolves the selected manager labels and searches published Voice agents for the current flow. */
export const useManagerAgentOptions = (targets: string[]) => {
  const currentFlowId = useCurrentFlowStore((state) => state.currentFlow.id);
  const currentSpaceId = useCurrentFlowStore((state) => state.currentFlow.spaceId);
  const queryClient = useQueryClient();
  const queryKey = useMemo(
    () => [PUBLISHED_AGENTS_QUERY_KEY, currentSpaceId ?? "central"],
    [currentSpaceId],
  );
  const { data, isLoading, isError } = useQuery({
    queryKey,
    queryFn: getPublishFlowVersions,
    staleTime: PUBLISHED_AGENTS_STALE_TIME,
  });

  const options = getPublishedVoiceAgentOptions(data, currentFlowId);
  const staleManagerIds = isLoading || isError ? [] : getStaleManagerIds(options, targets);

  const searchOptions = useCallback(
    async (query: string, exclude: string): Promise<ManagerAgentOption[]> => {
      const agents = await queryClient.ensureQueryData({
        queryKey,
        queryFn: getPublishFlowVersions,
        staleTime: PUBLISHED_AGENTS_STALE_TIME,
      });
      const excluded = new Set(exclude.split("|").filter(Boolean));
      return filterManagerAgentOptions(
        getPublishedVoiceAgentOptions(agents, currentFlowId),
        query,
      ).filter((option) => !excluded.has(option.id));
    },
    [currentFlowId, queryClient, queryKey],
  );

  return { options, staleManagerIds, isError, isLoading, searchOptions };
};
