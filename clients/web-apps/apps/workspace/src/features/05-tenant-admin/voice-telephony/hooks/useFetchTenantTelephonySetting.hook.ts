import { useQuery } from "@tanstack/react-query";

import { getTenantTelephonySetting } from "../apis/voice-telephony.apis";
import { TENANT_TELEPHONY_SETTING_QUERY_KEY } from "../constants";

/**
 * Fetches the tenant-wide Twilio telephony setting.
 */
export const useFetchTenantTelephonySetting = () => {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: TENANT_TELEPHONY_SETTING_QUERY_KEY,
    queryFn: getTenantTelephonySetting,
  });

  return { setting: data?.data ?? null, isLoading, isError, refetch };
};
