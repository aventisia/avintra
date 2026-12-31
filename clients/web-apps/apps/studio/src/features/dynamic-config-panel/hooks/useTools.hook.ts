import { useUserSessionStore } from "@avplatform/ui/stores";
import { useQuery } from "@tanstack/react-query";
import { useShallow } from "zustand/react/shallow";

import { useCurrentFlowStore } from "@/stores/current-flow-store";
import { getStudioSpaceId } from "@/utils/space-headers";

import { getQueuesByAgent } from "../apis/queues-apis";
import { getUsableToolCatalog, getUsableToolOperations, getUsableTools } from "../apis/tools.apis";

export const USABLE_TOOLS_QUERY_KEY = ["usable-tools"] as const;
export const USABLE_TOOL_OPERATIONS_QUERY_KEY = ["usable-tool-operations"] as const;
export const USABLE_TOOL_CATALOG_QUERY_KEY = ["usable-tool-catalog"] as const;
export const AGENT_QUEUES_QUERY_KEY = ["agent-queues"] as const;

/**
 * Fetches the tools the current user can use (platform, personal, shared and tenant-wide).
 */
export const useUsableTools = () => {
  const tenantId = useUserSessionStore(useShallow((state) => state.userSession?.tenantId ?? ""));

  const flowId = useCurrentFlowStore((state) => state.currentFlow.id);

  return useQuery({
    queryKey: [...USABLE_TOOLS_QUERY_KEY, tenantId, getStudioSpaceId(), flowId],
    queryFn: () => getUsableTools(flowId),
    enabled: Boolean(tenantId),
  });
};

/**
 * Fetches the usable tools together with their operations in one payload.
 */
export const useUsableToolCatalog = (options?: { enabled?: boolean }) => {
  const tenantId = useUserSessionStore(useShallow((state) => state.userSession?.tenantId ?? ""));

  const flowId = useCurrentFlowStore((state) => state.currentFlow.id);

  return useQuery({
    queryKey: [...USABLE_TOOL_CATALOG_QUERY_KEY, tenantId, getStudioSpaceId(), flowId],
    queryFn: () => getUsableToolCatalog(flowId),
    enabled: Boolean(tenantId) && (options?.enabled ?? true),
  });
};

/**
 * Fetches the operations exposed by a single usable tool, together with the credential type required to invoke it.
 */
export const useUsableToolOperations = (toolId?: string) => {
  const tenantId = useUserSessionStore(useShallow((state) => state.userSession?.tenantId ?? ""));

  return useQuery({
    queryKey: [...USABLE_TOOL_OPERATIONS_QUERY_KEY, toolId, tenantId, getStudioSpaceId()],
    queryFn: () => getUsableToolOperations(toolId as string),
    enabled: Boolean(tenantId && toolId),
  });
};

/**
 * Fetches the queues the current agent may use under Agent access.
 */
export const useAgentQueues = (enabled = true) => {
  const tenantId = useUserSessionStore(useShallow((state) => state.userSession?.tenantId ?? ""));
  const flowVersionId = useCurrentFlowStore((state) => state.currentFlow.versionId);

  return useQuery({
    queryKey: [...AGENT_QUEUES_QUERY_KEY, flowVersionId],
    queryFn: () => getQueuesByAgent(flowVersionId),
    enabled: Boolean(tenantId && flowVersionId) && enabled,
  });
};
