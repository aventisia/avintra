import { useQuery } from "@tanstack/react-query";

import { getTelephonyPhoneNumbers } from "../apis/voice-telephony.apis";
import { TELEPHONY_PHONE_NUMBERS_QUERY_KEY } from "../constants";

/**
 * Fetches the tenant's mapped phone numbers.
 */
export const useFetchTelephonyPhoneNumbers = () => {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: TELEPHONY_PHONE_NUMBERS_QUERY_KEY,
    queryFn: getTelephonyPhoneNumbers,
  });

  return { phoneNumbers: data?.data ?? [], isLoading, isError, refetch };
};
