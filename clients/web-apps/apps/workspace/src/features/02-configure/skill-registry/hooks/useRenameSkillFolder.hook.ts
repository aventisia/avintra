import { IHttpResponse } from "@avplatform/ui/dtos";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useEnvironmentStore } from "@/stores/environment-store";

import { renameSkillFolder } from "../apis/skill-registry-file.apis";
import { DETAIL_DATA_QUERY_KEY } from "../constants";
import { SkillFileDto } from "../dtos/skill-file.dto";
import { buildRenamedSkillFilePath } from "../utils/skill-file-path.util";
import { invalidateSkillQueries } from "../utils/skill-query.util";

interface RenameSkillFolderPayload {
  folderPath: string;
  newFolderPath: string;
}

/**
 * Renames a skill folder path, refreshing the files, versions and skill caches.
 */
export const useRenameSkillFolder = (
  skillId: string,
  onRenamed?: (oldFolderPath: string, newFolderPath: string) => void,
) => {
  const queryClient = useQueryClient();
  const env = useEnvironmentStore((state) => state.env);

  return useMutation({
    mutationFn: ({ folderPath, newFolderPath }: RenameSkillFolderPayload) =>
      renameSkillFolder(skillId, { folderPath, newFolderPath }),
    onSuccess: (response, variables) => {
      onRenamed?.(variables.folderPath, variables.newFolderPath);
      const renamedFiles = response.data ?? [];
      const renamedById = new Map(renamedFiles.map((file) => [file.id, file]));
      const filesQueryKey = [...DETAIL_DATA_QUERY_KEY, skillId, env];
      queryClient.setQueryData(filesQueryKey, (old: IHttpResponse<SkillFileDto[]> | undefined) =>
        old?.data
          ? {
              ...old,
              data: old.data.map((file) => {
                const renamed = renamedById.get(file.id);
                const renamedFileName =
                  renamed?.fileName ??
                  buildRenamedSkillFilePath(
                    file.fileName,
                    variables.folderPath,
                    variables.newFolderPath,
                  );
                if (renamedFileName === file.fileName && !renamed) return file;
                return {
                  ...file,
                  fileName: renamedFileName,
                  fileType: renamed?.fileType ?? file.fileType,
                };
              }),
            }
          : old,
      );
      queryClient.setQueriesData(
        {
          predicate: (query) =>
            query.queryKey[0] === DETAIL_DATA_QUERY_KEY[0] &&
            query.queryKey[1] === skillId &&
            query.queryKey[2] === "FILE" &&
            query.queryKey[4] === env,
        },
        (old: IHttpResponse<SkillFileDto> | undefined) =>
          old?.data
            ? {
                ...old,
                data: {
                  ...old.data,
                  fileName: buildRenamedSkillFilePath(
                    old.data.fileName,
                    variables.folderPath,
                    variables.newFolderPath,
                  ),
                },
              }
            : old,
      );
      toast.success(response.message || "Folder renamed");
      invalidateSkillQueries(queryClient, skillId);
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });
};
