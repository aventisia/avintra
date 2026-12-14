import { useQuery } from "@tanstack/react-query";
import { useShallow } from "zustand/react/shallow";

import { getSelectableVaultCredentialOptions } from "@/features/02-configure/vault-credentials/apis/vault-credentials.apis";
import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

/**
 * Fetches the current space's Twilio vault credentials as select options keyed by credential ID.
 */
export const useFetchTwilioCredentials = () => {
  const { currentSpace } = useCurrentSpaceStore(
    useShallow((state) => ({
      currentSpace: state.currentSpace,
    })),
  );
  const env = useEnvironmentStore((state) => state.env);

  const { data, isLoading } = useQuery({
    queryKey: ["spaceTwilioCredentials", currentSpace?.id, env],
    queryFn: () => getSelectableVaultCredentialOptions("Twilio", true),
  });

  return { credentials: data?.data ?? [], isLoading };
};
