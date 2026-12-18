import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { deleteSkillFile } from "../apis/skill-registry-file.apis";
import { invalidateSkillQueries } from "../utils/skill-query.util";

/**
 * Deletes a skill file and refreshes the skill detail, files, versions and list.
 */
export const useDeleteSkillFile = (skillId: string) => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (fileId: string) => deleteSkillFile(skillId, fileId),
    onSuccess: () => {
      toast.success("File deleted successfully");
      invalidateSkillQueries(queryClient, skillId);
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });
};
