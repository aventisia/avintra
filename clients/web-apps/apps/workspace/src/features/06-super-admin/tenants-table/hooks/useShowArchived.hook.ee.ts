import { TABLE_CN_DEFAULT_QUERY_KEYS } from "@avplatform/ui/table-cn";
import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

import {
  PLAN_QUERY_PARAM,
  SHOW_ARCHIVED_QUERY_PARAM,
  SHOW_ARCHIVED_QUERY_VALUE,
} from "../constants";

/**
 * Whether archived tenants are listed, kept in the URL (`archived=1`); hidden by default.
 */
export const useShowArchived = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const showArchived = searchParams.get(SHOW_ARCHIVED_QUERY_PARAM) === SHOW_ARCHIVED_QUERY_VALUE;

  const setShowArchived = useCallback(
    (nextShowArchived: boolean) =>
      setSearchParams(
        (params) => {
          if (nextShowArchived) params.set(SHOW_ARCHIVED_QUERY_PARAM, SHOW_ARCHIVED_QUERY_VALUE);
          else params.delete(SHOW_ARCHIVED_QUERY_PARAM);
          params.delete(TABLE_CN_DEFAULT_QUERY_KEYS.page);
          params.delete(PLAN_QUERY_PARAM);
          return params;
        },
        { replace: true, preventScrollReset: true },
      ),
    [setSearchParams],
  );

  return { showArchived, setShowArchived };
};
