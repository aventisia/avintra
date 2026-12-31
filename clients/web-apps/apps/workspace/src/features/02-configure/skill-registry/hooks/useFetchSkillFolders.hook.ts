import { toast } from "@avplatform/ui/sonner";
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { getSkillFolders } from "../apis/skill-folders-table.apis";
import { getSkillFoldersQueryKey } from "../utils/skill-query.util";

const SKILL_FOLDERS_FETCH_ERROR_TOAST_ID = "skill-folders-fetch-error";

/**
 * Fetches the platform folders and the current tenant's folders.
 */
export const useFetchSkillFolders = () => {
  const queryKey = getSkillFoldersQueryKey();
  const { data, isFetching, isLoading, isError, error, isSuccess } = useQuery({
    queryKey,
    queryFn: getSkillFolders,
  });

  useEffect(() => {
    if (isError) {
      toast.error(error?.toString() ?? "Failed to fetch skill folders", {
        id: SKILL_FOLDERS_FETCH_ERROR_TOAST_ID,
      });
    }
  }, [error, isError]);

  return {
    folders: data?.data,
    isFetching,
    isLoading,
    isError,
    isSuccess,
    queryKey,
  };
};
