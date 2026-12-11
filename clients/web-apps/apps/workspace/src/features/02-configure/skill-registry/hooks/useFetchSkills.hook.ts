import { toast } from "@avplatform/ui/sonner";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { useShallow } from "zustand/react/shallow";

import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

import { getPlatformSkills, getSkills } from "../apis/skill-registry.apis";
import { DATA_QUERY_KEY } from "../constants";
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
  // (single endpoint); the platform key holds the effective library catalog. Both include
  // the current space and env and share the DATA_QUERY_KEY prefix so a single
  // invalidation refetches them together.
  const listQueryKey = [...DATA_QUERY_KEY, space, env];
  const platformQueryKey = [...DATA_QUERY_KEY, "PLATFORM", space, env];

  const listQuery = useQuery({
    queryKey: listQueryKey,
    queryFn: () => getSkills(),
    enabled: isSpaceScope && !isLibraryView,
  });

  const platformQuery = useQuery({
    queryKey: platformQueryKey,
    queryFn: () => getPlatformSkills(),
    enabled: !isSpaceScope || isLibraryView,
  });

  const isError = listQuery.isError || platformQuery.isError;
  const error = listQuery.error || platformQuery.error;

  // Show toast on fetch error
  useEffect(() => {
    if (isError) toast.error(error?.toString() ?? "Failed to fetch skills");
  }, [error, isError]);

  const activeQuery = isLibraryView ? platformQuery : listQuery;

  // Scope the merged library catalog to the curation page: the platform
  // (Multi-tenant console) page lists global rows only, so tenant-added and
  // custom rows never appear there. The tenant page partitions the catalog
  // with its Tenant/Platform tabs, and the space Library tab keeps the full
  // effective catalog. Tenant and space views hide skills disabled
  // platform-wide at the source, while tenant opt-outs stay visible so they
  // can be re-enabled.
  const scopedData = useMemo(() => {
    const source = activeQuery.data;
    if (!source?.data) return source;
    const visible =
      scope === "platform"
        ? source.data
        : source.data.filter(
            (skill) =>
              !(
                skill.isGlobal === true &&
                skill.isActive === false &&
                skill.isTenantDisabled !== true
              ),
          );
    if (scope === "platform") {
      return { ...source, data: visible.filter((skill) => skill.isGlobal === true) };
    }
    if (scope === "tenant" && activeTab === "platform") {
      return { ...source, data: visible.filter((skill) => skill.isGlobal === true) };
    }
    if (scope === "tenant") {
      return { ...source, data: visible.filter((skill) => skill.isGlobal !== true) };
    }
    return { ...source, data: visible };
  }, [activeQuery.data, scope, activeTab]);

  // Return isFetching and isLoading flag
  return {
    data: scopedData,
    isError,
    isFetching: activeQuery.isFetching,
    isLoading: activeQuery.isLoading,
  };
};
