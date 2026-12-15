import { useSearchParams } from "react-router-dom";

import { DATA_QUERY_KEY, TABLE_TAB_QUERY_PARAM } from "../constants/tools-table.constants";

/**
 * Returns which tools tab is active and the query key used to invalidate the
 * merged tools list.
 *
 * The default ("all") tab merges the current-space (personal) and shared-with-user
 * lists; the "library" tab shows the platform default tools with the user's
 * connected catalog on top. The query key is the base prefix of the lists so
 * mutations refetch every one.
 */
export const useTableTab = () => {
  const [searchParams] = useSearchParams();

  const tab = searchParams.get(TABLE_TAB_QUERY_PARAM);
  // IMPORTANT NOTE: the My connectors tab folded into Library, so legacy ?tab=connectors links land here.
  const isPlatformTab = tab === "library" || tab === "connectors";
  const isReadOnly = isPlatformTab;

  return {
    isPlatformTab,
    isReadOnly,
    queryKey: DATA_QUERY_KEY,
  };
};
