import { type IHttpResponse } from "@avplatform/ui/dtos";
import { toast } from "@avplatform/ui/sonner";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useShallow } from "zustand/react/shallow";

import { ROLE_OM, ROLE_TA } from "@/constants/roles";

import { getPlatformTools, setToolEnabledState } from "../apis/tools.apis";
import { ToolDto } from "../dtos/index";

export const TENANT_TOOLS_LIBRARY_QUERY_KEY = ["tenant-tools-library"] as const;

type ToggleTenantLibraryToolPayload = {
  id: string;
  isEnabled: boolean;
};

/**
 * Tenant library tools with the per-tenant on/off switch, for the Admin console tool library page.
 * Only tenant-admins and orchestrator-managers may toggle.
 */
export const useTenantLibraryTools = () => {
  const queryClient = useQueryClient();
  const { userSession } = useUserSessionStore(
    useShallow((state) => ({
      userSession: state.userSession,
    })),
  );

  const roles = userSession?.userRoles ?? [];
  const canToggle = roles.includes(ROLE_TA) || roles.includes(ROLE_OM);

  const toolsQuery = useQuery({
    queryKey: TENANT_TOOLS_LIBRARY_QUERY_KEY,
    queryFn: getPlatformTools,
    staleTime: 30_000,
  });

  const { mutate: toggle, isPending } = useMutation({
    mutationFn: ({ id, isEnabled }: ToggleTenantLibraryToolPayload) =>
      setToolEnabledState(id, isEnabled),
    onMutate: async ({ id, isEnabled }) => {
      await queryClient.cancelQueries({ queryKey: TENANT_TOOLS_LIBRARY_QUERY_KEY });

      const previous = queryClient.getQueryData<IHttpResponse<ToolDto[]>>(
        TENANT_TOOLS_LIBRARY_QUERY_KEY,
      );

      queryClient.setQueryData<IHttpResponse<ToolDto[]>>(TENANT_TOOLS_LIBRARY_QUERY_KEY, (old) =>
        old
          ? {
              ...old,
              data: old.data.map((tool) =>
                tool.id === id ? { ...tool, isActive: isEnabled } : tool,
              ),
            }
          : old,
      );

      return { previous };
    },
    onError: (error, _payload, context) => {
      if (context?.previous) {
        queryClient.setQueryData(TENANT_TOOLS_LIBRARY_QUERY_KEY, context.previous);
      }
      toast.error(getMutationErrorMessage(error));
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: TENANT_TOOLS_LIBRARY_QUERY_KEY });
    },
  });

  return {
    tools: toolsQuery.data?.data ?? [],
    isLoading: toolsQuery.isLoading,
    isError: toolsQuery.isError,
    canToggle,
    isPending,
    toggle,
  };
};
