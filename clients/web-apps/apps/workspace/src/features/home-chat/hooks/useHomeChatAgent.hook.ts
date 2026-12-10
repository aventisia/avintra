import { useQuery } from "@tanstack/react-query";

import { getChatAgent } from "../apis/assist-chat.apis";
import { HOME_CHAT_AGENT_QUERY_KEY } from "../constants/home-chat.constant";

/** A Home chat's published agent, with the name and model its locked composer shows. */
export const useHomeChatAgent = (flowVersionId?: string | null) => {
  const query = useQuery({
    queryKey: [...HOME_CHAT_AGENT_QUERY_KEY, flowVersionId],
    queryFn: () => getChatAgent(flowVersionId!),
    enabled: !!flowVersionId,
    staleTime: 60_000,
  });

  return {
    agent: query.data?.data,
    isLoading: query.isLoading,
    isError: query.isError,
  };
};
