import { useQuery } from "@tanstack/react-query";

import { getTwoFactorStatus } from "../apis/my-account-apis";
import { UN_QUERY_KEY_TWO_FACTOR_STATUS } from "../constants/constants";

export const useTwoFactorStatus = () => {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: UN_QUERY_KEY_TWO_FACTOR_STATUS,
    queryFn: getTwoFactorStatus,
  });

  return { status: data?.data ?? null, isLoading, isError, refetch };
};
