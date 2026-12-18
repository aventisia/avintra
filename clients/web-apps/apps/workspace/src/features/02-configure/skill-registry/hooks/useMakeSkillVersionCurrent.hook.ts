import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { makeSkillVersionCurrent } from "../apis/skill-registry-version.apis";
import { invalidateSkillQueries } from "../utils/skill-query.util";

/**
 * Reverts the live skill and its files to a chosen version and refreshes all skill queries.
 */
export const useMakeSkillVersionCurrent = (skillId: string) => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (versionId: string) => makeSkillVersionCurrent(skillId, versionId),
    onSuccess: (response) => {
      toast.success(response.message || "Version made current");
      invalidateSkillQueries(queryClient, skillId);
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });
};
