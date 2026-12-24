import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentSpaceStore } from "@/stores/current-space-store";

import { getConnectors } from "../apis/tools.apis";
import { DATA_QUERY_KEY } from "../constants/tools-table.constants";

export const getConnectorsQueryKey = (spaceId: string) =>
  [...DATA_QUERY_KEY, "MY_CONNECTORS", spaceId] as const;

/**
 * Loads every tool the user can add to their connector catalog, with its
 * current connection state, and refreshes both this list and the tools table
 * after a catalog change.
 */
export const useConnectors = (enabled = true) => {
  const queryClient = useQueryClient();
  const spaceId = useCurrentSpaceStore((state) => state.currentSpace?.id ?? "");
  const queryKey = getConnectorsQueryKey(spaceId);
  const query = useQuery({
    queryKey,
    queryFn: () => getConnectors(),
    staleTime: 30_000,
    enabled,
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey });
    void queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
  };

  const reportError = (error: unknown) =>
    toast.error(getMutationErrorMessage(error) || "That connector change failed.");

  return { ...query, refresh, reportError };
};
