import { toast } from "@avplatform/ui/sonner";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { useShallow } from "zustand/react/shallow";

import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

import {
  getPlatformVaultCredentials,
  getTenantVaultCredentials,
  getVaultCredentials,
} from "../apis/vault-credentials.apis";
import { DATA_QUERY_KEY, PLATFORM_DATA_QUERY_KEY, TENANT_DATA_QUERY_KEY } from "../constants";
import { useVaultCredentialScope } from "../contexts/vault-credential-scope.context";

/**
 * Fetches the vault credentials of the current scope: for the space scope the
 * current-space (personal) and shared-with-user lists, merged into a single list.
 * @returns An object containing the merged data, isFetching flag, and isLoading flag.
 */
export const useFetchVaultCredentials = () => {
  const { currentSpace } = useCurrentSpaceStore(
    useShallow((state) => ({
      currentSpace: state.currentSpace,
    })),
  );
  const env = useEnvironmentStore((state) => state.env);
  const space = currentSpace?.id ?? "";
  const scope = useVaultCredentialScope();

  const isSpaceScope = scope === "space";
  const adminListQueries = {
    tenant: { queryKey: TENANT_DATA_QUERY_KEY, queryFn: getTenantVaultCredentials },
    platform: { queryKey: PLATFORM_DATA_QUERY_KEY, queryFn: getPlatformVaultCredentials },
  };

  const personal = useQuery(
    isSpaceScope
      ? {
          queryKey: [...DATA_QUERY_KEY, space, env],
          queryFn: () => getVaultCredentials({ isPersonal: true }),
        }
      : adminListQueries[scope],
  );
  const shared = useQuery({
    queryKey: [...DATA_QUERY_KEY, "SHARED", space, env],
    queryFn: () => getVaultCredentials({ isPersonal: false }),
    enabled: isSpaceScope,
  });
  const results = [personal, shared];

  const data = useMemo(() => {
    const personalData = personal.data;
    const sharedData = shared.data;
    if (!personalData && !sharedData) return undefined;
    return {
      statusCode: Math.max(personalData?.statusCode ?? 0, sharedData?.statusCode ?? 0),
      message: "",
      data: [...(personalData?.data ?? []), ...(sharedData?.data ?? [])],
    };
  }, [personal.data, shared.data]);

  const isError = results.some((r) => r.isError);
  const error = results.find((r) => r.error)?.error;

  useEffect(() => {
    if (isError) toast.error(error?.toString() ?? "Failed to fetch vault credentials");
  }, [error, isError]);

  return {
    data,
    isFetching: results.some((r) => r.isFetching),
    isLoading: results.some((r) => r.isLoading),
  };
};
