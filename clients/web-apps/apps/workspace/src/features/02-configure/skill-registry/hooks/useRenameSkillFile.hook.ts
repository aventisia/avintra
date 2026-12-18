import { IHttpResponse } from "@avplatform/ui/dtos";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useEnvironmentStore } from "@/stores/environment-store";

import { renameSkillFile } from "../apis/skill-registry-file.apis";
import { DETAIL_DATA_QUERY_KEY } from "../constants";
import { SkillFileDto } from "../dtos/skill-file.dto";
import { invalidateSkillQueries } from "../utils/skill-query.util";

interface RenameSkillFilePayload {
  fileId: string;
  oldFileName: string;
  fileName: string;
}

/**
 * Renames one skill file path and refreshes the file, version and skill caches.
 */
export const useRenameSkillFile = (
  skillId: string,
  onRenamed?: (oldFileName: string, newFileName: string) => void,
) => {
  const queryClient = useQueryClient();
  const env = useEnvironmentStore((state) => state.env);

  return useMutation({
    mutationFn: ({ fileId, fileName }: RenameSkillFilePayload) =>
      renameSkillFile(skillId, fileId, { fileName }),
    onSuccess: (response, variables) => {
      const renamed = response.data;
      const renamedFileName = renamed?.fileName ?? variables.fileName;
      onRenamed?.(variables.oldFileName, renamedFileName);
      const filesQueryKey = [...DETAIL_DATA_QUERY_KEY, skillId, env];
      queryClient.setQueryData(filesQueryKey, (old: IHttpResponse<SkillFileDto[]> | undefined) =>
        old?.data
          ? {
              ...old,
              data: old.data.map((file) =>
                file.id === variables.fileId
                  ? {
                      ...file,
                      fileName: renamedFileName,
                      fileType: renamed?.fileType ?? file.fileType,
                    }
                  : file,
              ),
            }
          : old,
      );
      const fileQueryKey = [...DETAIL_DATA_QUERY_KEY, skillId, "FILE", variables.fileId, env];
      queryClient.setQueryData(fileQueryKey, (old: IHttpResponse<SkillFileDto> | undefined) =>
        old?.data
          ? {
              ...old,
              data: {
                ...old.data,
                fileName: renamedFileName,
                fileType: renamed?.fileType ?? old.data.fileType,
              },
            }
          : old,
      );
      toast.success(response.message || "File renamed");
      invalidateSkillQueries(queryClient, skillId);
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });
};
