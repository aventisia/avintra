import { toast } from "@avplatform/ui/sonner";
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { useEnvironmentStore } from "@/stores/environment-store";

import { getSkillFile } from "../apis/skill-registry-file.apis";
import { DETAIL_DATA_QUERY_KEY } from "../constants";

/**
 * Fetches one skill file including its content for the selected file pane.
 */
export const useFetchSkillFile = (skillId: string, fileId: string | null) => {
  const env = useEnvironmentStore((state) => state.env);
  const query = useQuery({
    queryKey: [...DETAIL_DATA_QUERY_KEY, skillId, "FILE", fileId, env],
    queryFn: () => getSkillFile(skillId, fileId ?? ""),
    enabled: Boolean(skillId && fileId),
  });

  useEffect(() => {
    if (query.isError) toast.error(query.error.toString());
  }, [query.error, query.isError]);

  return query;
};
