import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useEnvironmentStore } from "@/stores/environment-store";

import { updateSkillFile } from "../apis/skill-registry-file.apis";
import { DETAIL_DATA_QUERY_KEY } from "../constants";
import { SkillFileDto } from "../dtos/skill-file.dto";
import { invalidateSkillQueries } from "../utils/skill-query.util";

interface SaveSkillFilePayload {
  fileId: string;
  content: string;
}

/**
 * Saves one skill file's content and refreshes the skill detail, files, versions and list.
 */
export const useSaveSkillFile = (skillId: string) => {
  const queryClient = useQueryClient();
  const env = useEnvironmentStore((state) => state.env);

  return useMutation({
    mutationFn: ({ fileId, content }: SaveSkillFilePayload) =>
      updateSkillFile(skillId, fileId, { content }),
    onSuccess: (response, variables) => {
      const fileQueryKey = [...DETAIL_DATA_QUERY_KEY, skillId, "FILE", variables.fileId, env];
      queryClient.setQueryData(fileQueryKey, (old: { data?: SkillFileDto } | undefined) =>
        old?.data ? { ...old, data: { ...old.data, content: variables.content } } : old,
      );
      toast.success(response.message || "File saved");
      invalidateSkillQueries(queryClient, skillId);
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });
};
