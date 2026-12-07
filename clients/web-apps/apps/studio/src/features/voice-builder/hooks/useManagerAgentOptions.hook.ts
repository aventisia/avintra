import { useQuery } from "@tanstack/react-query";

import { getFlows } from "@/features/flows-popover/apis/flows-table-apis";
import { FLOWS_QUERY_KEY } from "@/features/flows-popover/constants/constants";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getManagerAgentOptions } from "../utils/voice-handover.util";

/** Loads the manager picker's published Voice agents for the current flow. */
export const useManagerAgentOptions = () => {
  const currentFlowId = useCurrentFlowStore((state) => state.currentFlow.id);
  const { data, isLoading, isError } = useQuery({
    queryKey: FLOWS_QUERY_KEY,
    queryFn: () => getFlows(),
  });

  return {
    options: getManagerAgentOptions(data?.data, currentFlowId),
    isLoading,
    isError,
  };
};
