import { type IHttpResponse } from "@avplatform/ui/dtos";
import { toast } from "@avplatform/ui/sonner";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useShallow } from "zustand/react/shallow";

import { ROLE_SA } from "@/constants/roles";

import { setSkillGlobalState } from "../apis/skill-registry.apis";
import { DATA_QUERY_KEY, DETAIL_DATA_QUERY_KEY } from "../constants";
import { SkillTableDto } from "../dtos/skill-table.dto";

type ToggleGlobalSkillPayload = {
  id: string;
  isEnabled: boolean;
};

/**
 * Switches a global library skill on or off platform-wide, updating the list
 * optimistically. Only super-admins may toggle.
 */
export const useToggleGlobalSkill = () => {
  const queryClient = useQueryClient();
  const { userSession } = useUserSessionStore(
    useShallow((state) => ({
      userSession: state.userSession,
    })),
  );

  const roles = userSession?.userRoles ?? [];
  const canToggle = roles.includes(ROLE_SA);

  const { mutate: toggle, isPending } = useMutation({
    mutationFn: ({ id, isEnabled }: ToggleGlobalSkillPayload) => setSkillGlobalState(id, isEnabled),
    onMutate: async ({ id, isEnabled }) => {
      await queryClient.cancelQueries({ queryKey: DATA_QUERY_KEY });

      const previousLists = queryClient.getQueriesData<IHttpResponse<SkillTableDto[]>>({
        queryKey: DATA_QUERY_KEY,
      });
      const detailQueryKey = [...DETAIL_DATA_QUERY_KEY, id];
      const previousDetail = queryClient.getQueryData<IHttpResponse<SkillTableDto>>(detailQueryKey);

      queryClient.setQueriesData<IHttpResponse<SkillTableDto[]>>(
        { queryKey: DATA_QUERY_KEY },
        (old) =>
          old
            ? {
                ...old,
                data: old.data.map((skill) =>
                  skill.id === id ? { ...skill, isActive: isEnabled } : skill,
                ),
              }
            : old,
      );
      queryClient.setQueryData<IHttpResponse<SkillTableDto>>(detailQueryKey, (old) =>
        old?.data ? { ...old, data: { ...old.data, isActive: isEnabled } } : old,
      );

      return { previousLists, previousDetail, detailQueryKey };
    },
    onError: (error, _payload, context) => {
      context?.previousLists.forEach(([queryKey, data]) =>
        queryClient.setQueryData(queryKey, data),
      );
      if (context) {
        queryClient.setQueryData(context.detailQueryKey, context.previousDetail);
      }
      toast.error(getMutationErrorMessage(error));
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
      queryClient.invalidateQueries({ queryKey: DETAIL_DATA_QUERY_KEY });
    },
  });

  return { canToggle, isPending, toggle };
};
