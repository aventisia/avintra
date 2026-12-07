import { IHttpResponse } from "@avplatform/ui/dtos";
import { toast } from "@avplatform/ui/sonner";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { getModelProviders, upsertModelProvider } from "../apis/model-provider-apis";
import { TenantModelProviderDto } from "../dtos/model-provider-dto";
import {
  buildProviderDisabledPayload,
  withProviderDisabled,
} from "../utils/model-provider-payload.util";
import { MODEL_PROVIDERS_QUERY_KEY } from "./useFetchModelProviders";

type ModelProvidersResponse = IHttpResponse<TenantModelProviderDto[]>;

/**
 * Custom hook to turn one configured provider on or off from its card. Call it once per card:
 * the card updates at once and returns to its previous state when the save fails. The save is built
 * from a fresh read of the stored record, so another admin's recent model changes are not overwritten.
 */
export const useSetModelProviderDisabled = (config: TenantModelProviderDto) => {
  const queryClient = useQueryClient();

  const showDisabled = (isDisabled: boolean) =>
    queryClient.setQueryData<ModelProvidersResponse>(MODEL_PROVIDERS_QUERY_KEY, (current) =>
      current
        ? { ...current, data: withProviderDisabled(current.data, config.providerType, isDisabled) }
        : current,
    );

  return useMutation({
    mutationFn: async (isDisabled: boolean) => {
      const latest = await getModelProviders();
      const stored = latest.data.find((p) => p.providerType === config.providerType) ?? config;
      return upsertModelProvider(buildProviderDisabledPayload(stored, isDisabled));
    },
    onMutate: async (isDisabled) => {
      await queryClient.cancelQueries({ queryKey: MODEL_PROVIDERS_QUERY_KEY });
      showDisabled(isDisabled);
    },
    onError: (_error, isDisabled) => {
      showDisabled(!isDisabled);
      toast.error("Failed to update provider.");
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: MODEL_PROVIDERS_QUERY_KEY }),
  });
};
