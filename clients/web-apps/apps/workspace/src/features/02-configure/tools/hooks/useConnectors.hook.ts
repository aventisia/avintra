import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { getConnectors } from "../apis/tools.apis";
import { DATA_QUERY_KEY } from "../constants/tools-table.constants";

export const CONNECTORS_QUERY_KEY = [...DATA_QUERY_KEY, "MY_CONNECTORS"] as const;

/**
 * Loads every tool the user can add to their connector catalog, with its
 * current connection state, and refreshes both this list and the tools table
 * after a catalog change.
 */
export const useConnectors = (enabled = true) => {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: CONNECTORS_QUERY_KEY,
    queryFn: () => getConnectors(),
    staleTime: 30_000,
    enabled,
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: CONNECTORS_QUERY_KEY });
    void queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
  };

  const reportError = (error: unknown) =>
    toast.error(getMutationErrorMessage(error) || "That connector change failed.");

  return { ...query, refresh, reportError };
};
