import { FlowTypesEnum } from "@avplatform/ui/enums";
import { applyFlowInputsToVariables, deepParse } from "@avplatform/ui/utils";
import { useQuery } from "@tanstack/react-query";
import type { Edge, Node, Viewport } from "@xyflow/react";
import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { useShallow } from "zustand/react/shallow";

import { normalizeChatAgentGraph } from "@/features/react-flow/utils/chat-agent-graph.util";
import { normalizeVoiceAgentGraph } from "@/features/react-flow/utils/voice-agent-graph.util";
import { useDagreAutoLayout } from "@/hooks/useDagreAutoLayout";
import { useCurrentFlowStore } from "@/stores/current-flow-store";
import { useReactFlowExtStore } from "@/stores/react-flow-ext-store";
import { FlowVariablesObjectType } from "@/types/flow-variables-object-type";

import { getFlowToLoad } from "../apis/react-flow-apis";

export const useFetchFlowToLoad = () => {
  const [searchParams, setSearchParams] = useSearchParams();

  const flowId = searchParams.get("f");
  const versionId = searchParams.get("v") || undefined;
  // Run context carried through sub-flow navigation: `j` is the job id of the run whose
  // logs we are viewing, `rv` is the root flow version that owns those logs, and `rf` is
  // the root flow id (`f`/`v` always describe the current flow). All are preserved so that
  // opening a sub-flow keeps the execution-log panel and live maps alive.
  const jobId = searchParams.get("j") || undefined;
  const runVersionId = searchParams.get("rv") || undefined;
  const runFlowId = searchParams.get("rf") || undefined;

  const autoLayout = useDagreAutoLayout();

  const { setCurrentFlow, setIsFlowLoading } = useCurrentFlowStore(
    useShallow((state) => ({
      setCurrentFlow: state.setCurrentFlow,
      setIsFlowLoading: state.setIsFlowLoading,
    })),
  );
  const { versionTransitionId, setVersionTransition } = useCurrentFlowStore(
    useShallow((state) => ({
      versionTransitionId: state.versionTransitionId,
      setVersionTransition: state.setVersionTransition,
    })),
  );

  // Get ReactFlowExt store state & actions
  const {
    setFlowVariablesObject,
    setInputOutputObject,
    setIsPublished,
    setFlowType,
    hydrateFlow,
    setViewport: setViewportState,
  } = useReactFlowExtStore(
    useShallow((state) => ({
      setFlowVariablesObject: state.setFlowVariablesObject,
      setInputOutputObject: state.setInputOutputObject,
      setIsPublished: state.setIsPublished,
      setViewport: state.setViewport,
      hydrateFlow: state.hydrateFlow,
      setFlowType: state.setFlowType,
    })),
  );

  // Ensures hydration runs only once
  const hasHydratedRef = useRef(false);

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["flow", flowId, versionId],
    queryFn: () => getFlowToLoad(flowId!, versionId),
    enabled: !!flowId,

    // Prevent any automatic refetch
    staleTime: Infinity,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });

  // Track loading state in store
  useEffect(() => {
    setIsFlowLoading(isLoading);
  }, [isLoading, setIsFlowLoading]);

  useEffect(() => {
    if (versionId === versionTransitionId && versionTransitionId && !isLoading && !data?.data) {
      setVersionTransition(null);
    }
  }, [data?.data, isLoading, setVersionTransition, versionId, versionTransitionId]);

  // Reset hydration when the URL changes
  useEffect(() => {
    hasHydratedRef.current = false;
  }, [flowId, versionId]);

  // One-time hydration from server data
  useEffect(() => {
    if (!data?.data || hasHydratedRef.current) return;

    hasHydratedRef.current = true;

    const flowData = data.data;

    setCurrentFlow({
      id: flowData.id,
      name: flowData.name,
      versionId: flowData.versionId,
      versionNumber: flowData.versionNumber,
      isPublished: flowData.isPublished || false,
      isLocked: flowData.isLocked || false,
      isDraft: flowData.isDraft || false,
      isArchived: flowData.isArchived || false,
      type: flowData.type,
      description: flowData.description || "",
      accessType: flowData.accessLevel,
      inputOutputObject: flowData.inputOutputObject || "",
      spaceId: flowData.spaceId ?? null,
      // Preserve the run context when navigating into a sub-flow (block/call-agent), so
      // the local WebSocket stays subscribed and the execution-log panel keeps working.
      jobId,
      runVersionId,
      runFlowId,
    });

    setIsPublished(flowData.isPublished || false);
    setFlowType(flowData.type || FlowTypesEnum.Agent);

    // Ensure versionId is present in URL
    if (!searchParams.has("v")) {
      searchParams.set("v", flowData.versionId);
      setSearchParams(searchParams, { replace: true });
    }

    // Parse flow JSON safely
    const flow = deepParse(flowData.reactFlowObject) as unknown as {
      nodes: Node[];
      edges: Edge[];
      viewport: Viewport;
    };

    // Parse flow variables
    let flowVarObjs: FlowVariablesObjectType[] = [];
    try {
      const parsed = JSON.parse(flowData.flowVariablesObject);
      flowVarObjs = Array.isArray(parsed) ? parsed : [];
    } catch {
      flowVarObjs = [];
    }

    // Parse input/output
    const inputOutputObj = JSON.parse(flowData.inputOutputObject || JSON.stringify([]));

    if (flow) {
      const graph =
        flowData.type === FlowTypesEnum.ChatAgent
          ? normalizeChatAgentGraph(flow.nodes, flow.edges)
          : flowData.type === FlowTypesEnum.VoiceAgent
            ? normalizeVoiceAgentGraph(flow.nodes, flow.edges)
            : { nodes: flow.nodes, edges: flow.edges, flowVariablesObject: flowVarObjs };

      graph.flowVariablesObject = applyFlowInputsToVariables(
        graph.flowVariablesObject,
        inputOutputObj,
      );

      setFlowVariablesObject(graph.flowVariablesObject);
      setInputOutputObject(inputOutputObj);

      const loadedNodes = graph.nodes.map((node) =>
        node.type === "branchNode1" &&
        node.data?.name === "DefaultBranch" &&
        node.deletable === false
          ? { ...node, deletable: true }
          : node,
      );

      // Apply layout before hydration
      const { nodes, edges } = autoLayout({
        newEdges: graph.edges,
        newNodes: loadedNodes,
      });

      hydrateFlow(nodes, edges, graph.flowVariablesObject);

      // Store viewport reference
      setViewportState(flow.viewport);

      setTimeout(() => {
        setIsFlowLoading(false);
        if (flowData.versionId === useCurrentFlowStore.getState().versionTransitionId) {
          setVersionTransition(null);
        }
      }, 500);
    }

    // Update document title
    document.title = `${flowData.name} - ${import.meta.env.VITE_APP_NAME} | ${import.meta.env.VITE_COMPANY_NAME}`;
  }, [data?.data]);

  const flowData = data?.data;
  const isLoadError = Boolean(flowId) && !isLoading && !isFetching && !flowData;

  return { isLoading, flowData, isError: isLoadError, refetch };
};
