import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { moveSkillToFolder } from "../apis/skill-registry.apis";
import { DATA_QUERY_KEY } from "../constants";

type MoveTargetFolder = { id: string; name: string } | null;

type MoveSkillVariables = {
  skillId: string;
  skillName: string;
  /** Target folder, or null for the unfiled list. */
  folder: MoveTargetFolder;
};

/**
 * Moves a skill into a folder or back to the unfiled list. The row menu, drag and drop, and
 * the folder picker all use this hook.
 */
export const useMoveSkillToFolder = () => {
  const queryClient = useQueryClient();

  const { mutate, mutateAsync, isPending } = useMutation({
    mutationFn: ({ skillId, folder }: MoveSkillVariables) =>
      moveSkillToFolder({ skillId, folderId: folder?.id ?? null }),
    onError: (error) => toast.error(getMutationErrorMessage(error)),
    onSuccess: (_response, { skillName, folder }) => {
      toast.success(
        folder ? `Moved ${skillName} to ${folder.name}` : `Removed ${skillName} from its folder`,
        { className: "sonner-toaster-sm" },
      );
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY }),
  });

  return { moveSkill: mutate, moveSkillAsync: mutateAsync, isMoving: isPending };
};
