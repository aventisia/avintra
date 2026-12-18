import { toast } from "@avplatform/ui/sonner";
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { useEnvironmentStore } from "@/stores/environment-store";

import { getSkillVersions } from "../apis/skill-registry-version.apis";
import { DETAIL_DATA_QUERY_KEY } from "../constants";

/**
 * Fetches the metadata-only version history list for a skill, newest first.
 */
export const useFetchSkillVersions = (skillId: string) => {
  const env = useEnvironmentStore((state) => state.env);
  const query = useQuery({
    queryKey: [...DETAIL_DATA_QUERY_KEY, skillId, "VERSIONS", env],
    queryFn: () => getSkillVersions(skillId),
    enabled: Boolean(skillId),
  });

  useEffect(() => {
    if (query.isError) toast.error(query.error.toString());
  }, [query.error, query.isError]);

  return query;
};
