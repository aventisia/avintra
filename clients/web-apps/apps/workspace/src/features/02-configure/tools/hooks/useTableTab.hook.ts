import { useSearchParams } from "react-router-dom";

import { DATA_QUERY_KEY, TABLE_TAB_QUERY_PARAM } from "../constants/tools-table.constants";

/**
 * Returns which tools tab is active and the query key used to invalidate the
 * merged tools list.
 *
 * The default ("all") tab merges the current-space (personal) and shared-with-user
 * lists; the "library" tab shows the platform default tools; "connectors" shows
 * the user's Home chat catalog. The query key is the base prefix of the lists so
 * mutations refetch every one.
 */
export const useTableTab = () => {
  const [searchParams] = useSearchParams();

  const isPlatformTab = searchParams.get(TABLE_TAB_QUERY_PARAM) === "library";
  const isConnectorsTab = searchParams.get(TABLE_TAB_QUERY_PARAM) === "connectors";
  const isReadOnly = isPlatformTab;

  return {
    isPlatformTab,
    isConnectorsTab,
    isReadOnly,
    queryKey: DATA_QUERY_KEY,
  };
};
