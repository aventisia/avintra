import { useQuery } from "@tanstack/react-query";

import { getAgentsHistoryById } from "../apis/agents-history-apis";

export const useVersionHistoryDetail = (historyId: string | undefined) =>
  useQuery({
    queryKey: ["AGENT_HISTORY_DETAIL", historyId],
    queryFn: () => getAgentsHistoryById(historyId as string),
    enabled: Boolean(historyId),
    select: (res) => res.data,
  });
