import { QueryClient } from "@tanstack/react-query";

import { DATA_QUERY_KEY, DETAIL_DATA_QUERY_KEY } from "../constants";

/**
 * Invalidates the skill detail subtree and the skills list after a skill mutation.
 */
export const invalidateSkillQueries = (queryClient: QueryClient, skillId: string) => {
  void queryClient.invalidateQueries({ queryKey: [...DETAIL_DATA_QUERY_KEY, skillId] });
  void queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
};
