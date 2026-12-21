import { toast } from "@avplatform/ui/sonner";
import { QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { useLocation } from "react-router-dom";

import { FlowActionType } from "@/features/collaboration/dtos/collaboration-dtos";
import { useCollaborationStore } from "@/features/collaboration/stores/collaboration-store";
import { DATA_QUERY_KEY } from "@/features/flow-versions/constants";

import { publishFlow } from "../apis/react-flow-apis";

/**
 * Refreshes the flow and its version list after a publish, whether the response arrived or was lost.
 */
export const refreshPublishedFlow = (
  queryClient: QueryClient,
  flowId: string | null | undefined,
  versionId: string | undefined,
) => {
  void queryClient.refetchQueries({ queryKey: DATA_QUERY_KEY });
  void queryClient.refetchQueries({ queryKey: ["flow", flowId, versionId] });
};

export const usePublishFlowMutation = () => {
  const queryClient = useQueryClient();
  const location = useLocation();

  // Get flow id and version id from url
  const queryParams = useMemo(() => new URLSearchParams(location.search), [location.search]);
  const flowId = queryParams.get("f");
  const versionId = queryParams.get("v") || undefined;

  const { isPending, mutate } = useMutation({
    mutationFn: publishFlow,
    onSuccess: (httpResponse) => {
      // Success message
      refreshPublishedFlow(queryClient, flowId, versionId);
      toast.success(httpResponse?.message, {
        className: "sonner-toaster-sm",
      });
    },
  });

  // Collaboration guard: expose whether another user holds a publish lock.
  const flowActionLocks = useCollaborationStore((state) => state.flowActionLocks);
  const publishLocked = versionId
    ? !!flowActionLocks[`${versionId}:${FlowActionType.Publish}`]
    : false;

  return {
    isPending,
    mutate,
    publishLocked,
  };
};
