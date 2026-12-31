import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { pluralize } from "@/utils/pluralize.util";

import { deletePlatformSkillFolder, deleteSkillFolder } from "../apis/skill-folders-table.apis";
import { DATA_QUERY_KEY } from "../constants";
import { SkillFolderDto } from "../dtos/skill-folder.dto";

/**
 * Deletes a folder once confirmed; its skills return to the unfiled list.
 */
export const useDeleteSkillFolder = () => {
  const queryClient = useQueryClient();

  const { mutateAsync, isPending } = useMutation({
    mutationFn: (folder: SkillFolderDto) =>
      folder.isGlobal ? deletePlatformSkillFolder(folder.id) : deleteSkillFolder(folder.id),
    onSuccess: (_response, folder) => {
      const unfiledText =
        folder.skillCount > 0
          ? ` · ${folder.skillCount} ${pluralize(folder.skillCount, "skill")} moved to unfiled`
          : "";
      toast.success(`Deleted ${folder.name}${unfiledText}`, { className: "sonner-toaster-sm" });
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
    onSettled: () => queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY }),
  });

  return { deleteSkillFolder: mutateAsync, isDeleting: isPending };
};
