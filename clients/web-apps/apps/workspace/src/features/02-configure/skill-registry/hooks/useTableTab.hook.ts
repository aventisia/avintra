import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { useShallow } from "zustand/react/shallow";

import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

import { TABLE_TAB_QUERY_PARAM } from "../constants";
import { useSkillScope } from "../contexts/skill-scope.context";
import { getSkillLibraryQueryKey, getSkillListQueryKey } from "../utils/skill-query.util";

/**
 * Returns the skill scope, the active library view, the raw tab query value,
 * and the list query key.
 *
 * The space scope keeps the All/Library tabs: All shows the merged personal +
 * shared list, Library browses the effective library catalog read-only. The
 * tenant scope keeps Tenant/Platform tabs partitioning the same library
 * catalog into tenant-added and platform-provided rows. The platform scope is
 * a single-view management page backed by the platform endpoint, so its key is
 * the platform list key. Library keys include the scope because the admin pages
 * receive disabled skills that the space Library tab never does.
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
      isLibraryView ? getSkillLibraryQueryKey(scope, space, env) : getSkillListQueryKey(space, env),
    [isLibraryView, scope, space, env],
  );

  return {
    scope,
    isLibraryView,
    activeTab: searchParams.get(TABLE_TAB_QUERY_PARAM),
    queryKey,
  };
};
