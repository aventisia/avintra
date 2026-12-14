import { toast } from "@avplatform/ui/sonner";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useShallow } from "zustand/react/shallow";

import { ROLE_OM, ROLE_SA, ROLE_TA } from "@/constants/roles";

import { updateSkillFileRunnable } from "../apis/skill-registry-file.apis";
import { DETAIL_DATA_QUERY_KEY } from "../constants";
import { UpdateSkillFileRunnableDto } from "../dtos/update-skill-file-runnable.dto";

type SaveRunnablePayload = {
  fileId: string;
  dto: UpdateSkillFileRunnableDto;
};

/**
 * Saves a skill file's runnable marker and needs; only super admins, tenant
 * admins and orchestration managers may set them.
 */
export const useSkillFileRunnable = (skillId: string) => {
  const queryClient = useQueryClient();
  const { userSession } = useUserSessionStore(
    useShallow((state) => ({
      userSession: state.userSession,
    })),
  );

  const roles = userSession?.userRoles ?? [];
  const isSuperAdmin = roles.includes(ROLE_SA);
  const canMarkRunnable = isSuperAdmin || roles.includes(ROLE_TA) || roles.includes(ROLE_OM);

  const { mutate, isPending } = useMutation({
    mutationFn: ({ fileId, dto }: SaveRunnablePayload) =>
      updateSkillFileRunnable(skillId, fileId, dto),
    onSuccess: () => {
      toast.success("Skill script settings saved");
      queryClient.invalidateQueries({ queryKey: [...DETAIL_DATA_QUERY_KEY, skillId] });
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });

  return { canMarkRunnable, isSuperAdmin, isPending, save: mutate };
};
