import type { ISelectOption } from "@avplatform/ui/types";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getPublishFlowVersions } from "../apis/agent-table.apis";
import { getVoiceAgentOptions } from "../utils/voice-handover.util";

const MANAGER_AGENTS_QUERY_KEY = "manager-agents";
const MANAGER_AGENTS_STALE_TIME = 60_000;
const getManagerAgents = () => getPublishFlowVersions(true);

/** Loads the current space's Voice agent options, including accessible unpublished agents. */
export const useManagerAgentCatalog = (enabled = true) => {
  const currentFlowId = useCurrentFlowStore((state) => state.currentFlow.id);
  const currentSpaceId = useCurrentFlowStore((state) => state.currentFlow.spaceId);
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: [MANAGER_AGENTS_QUERY_KEY, currentSpaceId ?? "central"],
    queryFn: getManagerAgents,
    staleTime: MANAGER_AGENTS_STALE_TIME,
    enabled,
  });

  return { agents: data, currentFlowId, isLoading, isError, refetch };
};

/** The Voice agents the current flow can hand a call to, noting the unpublished ones. */
export const useManagerAgentOptions = () => {
  const { agents, currentFlowId, isLoading, isError } = useManagerAgentCatalog();

  const options = useMemo(
    () =>
      getVoiceAgentOptions(agents, currentFlowId).map(
        ({ id, name, isPublished }): ISelectOption => ({
          value: id,
          label: name,
          description: isPublished ? undefined : "Unpublished: calls cannot reach it yet",
        }),
      ),
    [agents, currentFlowId],
  );

  return { options, isLoading, isError };
};
