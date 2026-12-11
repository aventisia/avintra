import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { useShallow } from "zustand/react/shallow";

import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

import { DATA_QUERY_KEY, TABLE_TAB_QUERY_PARAM } from "../constants";
import { useSkillScope } from "../contexts/skill-scope.context";

/**
 * Returns the skill scope, the active library view, and the list query key.
 *
 * The space scope keeps the All/Library tabs: All shows the merged personal +
 * shared list, Library browses the effective library catalog read-only. The
 * tenant and platform scopes are single-view library management pages backed
 * by the platform endpoint, so their key is the platform list key.
 */
export const useTableTab = () => {
  const scope = useSkillScope();
  const [searchParams] = useSearchParams();

  // Current space id and environment scope the list query key.
  const { currentSpace } = useCurrentSpaceStore(
    useShallow((state) => ({
      currentSpace: state.currentSpace,
    })),
  );

  const env = useEnvironmentStore((state) => state.env);
  const space = currentSpace?.id ?? "";

  const isLibraryTab = searchParams.get(TABLE_TAB_QUERY_PARAM) === "platform";

  // Tenant and platform scopes manage the library; the space scope browses it.
  const isLibraryView = scope !== "space" || isLibraryTab;

  // Memoized so the key keeps a stable identity between renders; consumers use it
  // in effect dependencies and as a react-query key.
  const queryKey = useMemo(
    () =>
      isLibraryView ? [...DATA_QUERY_KEY, "PLATFORM", space, env] : [...DATA_QUERY_KEY, space, env],
    [isLibraryView, space, env],
  );

  return {
    scope,
    isLibraryView,
    queryKey,
  };
};
