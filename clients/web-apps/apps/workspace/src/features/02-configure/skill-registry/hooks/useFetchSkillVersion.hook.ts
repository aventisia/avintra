import { toast } from "@avplatform/ui/sonner";
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { useEnvironmentStore } from "@/stores/environment-store";

import { getSkillVersion } from "../apis/skill-registry-version.apis";
import { DETAIL_DATA_QUERY_KEY } from "../constants";

/**
 * Fetches one selected skill version including its read-only snapshot files.
 */
export const useFetchSkillVersion = (skillId: string, versionId: string | null) => {
  const env = useEnvironmentStore((state) => state.env);
  const query = useQuery({
    queryKey: [...DETAIL_DATA_QUERY_KEY, skillId, "VERSION", versionId, env],
    queryFn: () => getSkillVersion(skillId, versionId ?? ""),
    enabled: Boolean(skillId && versionId),
  });

  useEffect(() => {
    if (query.isError) toast.error(query.error.toString());
  }, [query.error, query.isError]);

  return query;
};
