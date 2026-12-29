import { toast } from "@avplatform/ui/sonner";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { useShallow } from "zustand/react/shallow";

import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

import { getPlatformSkills, getSkills } from "../apis/skill-registry.apis";
import { SkillTableDto } from "../dtos/skill-table.dto";
import { getSkillLibraryQueryKey, getSkillListQueryKey } from "../utils/skill-query.util";
import { useTableTab } from "./useTableTab.hook";

/**
 * Custom hook to fetch skills using react query.
 *
 * The space scope loads the merged personal + shared list on the All tab and
 * the effective library catalog on the Library tab. The tenant and platform
 * scopes always load the effective library catalog for curation.
 *
 * @returns An object containing the fetched data, isFetching flag, and isLoading flag.
 */
const isSwitchedOffPlatformWide = (skill: SkillTableDto) =>
  skill.isActive === false && skill.isTenantDisabled !== true;

export const useFetchSkills = () => {
  // Get the currently selected space so the query refetches when the space changes
  const { currentSpace } = useCurrentSpaceStore(
    useShallow((state) => ({
      currentSpace: state.currentSpace,
    })),
  );

  const env = useEnvironmentStore((state) => state.env);
  const space = currentSpace?.id ?? "";

  const { scope, isLibraryView, activeTab } = useTableTab();

  const isSpaceScope = scope === "space";

  // Stable, distinct keys. The list key holds the merged personal + shared payload
  // (single endpoint); the library key holds the effective library catalog. Both
  // include the current space and env and share the DATA_QUERY_KEY prefix so a
  // single invalidation refetches them together.
  const listQueryKey = getSkillListQueryKey(space, env);
  const platformQueryKey = getSkillLibraryQueryKey(scope, space, env);

  const listQuery = useQuery({
    queryKey: listQueryKey,
    queryFn: () => getSkills(),
    enabled: isSpaceScope && !isLibraryView,
  });

  const platformQuery = useQuery({
    queryKey: platformQueryKey,
    queryFn: () => getPlatformSkills(!isSpaceScope),
    enabled: !isSpaceScope || isLibraryView,
  });

  const isError = listQuery.isError || platformQuery.isError;
  const error = listQuery.error || platformQuery.error;

  // Show toast on fetch error
  useEffect(() => {
    if (isError) toast.error(error?.toString() ?? "Failed to fetch skills");
  }, [error, isError]);

  const activeQuery = isLibraryView ? platformQuery : listQuery;

  // Scope the merged library catalog to each page. The API already withholds
  // disabled skills from end users and returns them only to admins curating the
  // library. The platform (Multi-tenant console) page lists global rows only; the
  // tenant page partitions the catalog with its Tenant/Platform tabs and drops
  // rows switched off platform-wide, which only the platform page can turn on.
  const scopedData = useMemo(() => {
    const source = activeQuery.data;
    if (!source?.data) return source;
    if (scope === "platform") {
      return { ...source, data: source.data.filter((skill) => skill.isGlobal === true) };
    }
    if (scope === "tenant") {
      return {
        ...source,
        data: source.data.filter((skill) =>
          activeTab === "platform"
            ? skill.isGlobal === true && !isSwitchedOffPlatformWide(skill)
            : skill.isGlobal !== true,
        ),
      };
    }
    return source;
  }, [activeQuery.data, scope, activeTab]);

  // Return isFetching and isLoading flag
  return {
    data: scopedData,
    isError,
    isFetching: activeQuery.isFetching,
    isLoading: activeQuery.isLoading,
  };
};
