import { DeleteDDMenuItem } from "@avplatform/ui/dropdown-menu";
import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { deleteSkill } from "../../apis/skill-registry.apis";
import { DATA_QUERY_KEY, DETAIL_DATA_QUERY_KEY } from "../../constants";

interface SkillDetailsDeleteActionProps {
  skillId: string;
  skillName: string;
  listPath: string;
  allowLeave?: () => void;
}

/**
 * Deletes the current skill from the details actions menu and returns to the list.
 */
export const SkillDetailsDeleteAction = ({
  skillId,
  skillName,
  listPath,
  allowLeave,
}: SkillDetailsDeleteActionProps) => {
  const { showCustomAlertDialog } = useShowAlertHandler();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const deleteMutation = useMutation({
    mutationFn: () => deleteSkill(skillId),
    onSuccess: () => {
      toast.success("Skill deleted successfully");
      void queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
      void queryClient.invalidateQueries({ queryKey: DETAIL_DATA_QUERY_KEY });
      allowLeave?.();
      navigate(listPath);
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });

  return (
    <DeleteDDMenuItem
      onClick={() => {
        showCustomAlertDialog({
          isDestructive: true,
          title: "Delete skill?",
          description: `Are you sure you want to delete "${skillName}"? This may affect any agent that uses it.`,
          confirmBtnText: "Yes, delete",
          showLoadingOnConfirm: true,
          confirmActionFn: async () => {
            try {
              await deleteMutation.mutateAsync();
            } catch {
              // The error toast is shown by the mutation.
            }
          },
        });
      }}
    />
  );
};
