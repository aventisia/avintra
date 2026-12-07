import { deepParse } from "@avplatform/ui/utils";
import { useIsMutating, useQuery } from "@tanstack/react-query";
import { Edge, Node, Viewport, useReactFlow } from "@xyflow/react";
import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { useShallow } from "zustand/react/shallow";

import { ZOOM_ANIMATION_DURATION } from "@/constants";
import { normalizeLegacySubFlowNodes } from "@/features/react-flow/utils/normalize-legacy-subflow-nodes.util";
import { useReactFlowViewStore } from "@/stores/react-flow-view-store";

import { getAgentsHistoryById } from "../apis/agents-history-apis";

export const useReactFlowViewData = () => {
  const [searchParams] = useSearchParams();

  const historyId = searchParams.get("h");

  // IMPORTANT NOTE: preview writes to the isolated view store; the editable
  // /agent canvas (useReactFlowExtStore) must never see history selection.
  const {
    setNodes,
    setEdges,
    setFlowVariablesObject,
    setViewport: setViewportState,
    setVersionMeta,
  } = useReactFlowViewStore(
    useShallow((state) => ({
      setNodes: state.setNodes,
      setEdges: state.setEdges,
      setFlowVariablesObject: state.setFlowVariablesObject,
      setViewport: state.setViewport,
      setVersionMeta: state.setVersionMeta,
    })),
  );

  // Get react flow hook to set viewport
  const { fitView } = useReactFlow();

  // Clone progress shows as a canvas overlay like the flow loader, never as
  // the app-level takeover.
  const isCloning = useIsMutating({ mutationKey: ["clone-history"] }) > 0;

  //Get flow
  const { data, isLoading } = useQuery({
    queryKey: ["AGENT_HISTORY_DETAIL", historyId],
    queryFn: () => getAgentsHistoryById(historyId ?? ""),
    enabled: !!historyId,
    select: (res) => res.data,
  });

  useEffect(() => {
    if (!data) return;

    setVersionMeta({
      name: data.flowName ?? "",
      versionNumber: data.versionNumber ?? 0,
    });
    // Parse react flow object
    const flow = deepParse(data?.reactFlowObject ?? JSON.stringify([])) as unknown as {
      nodes: Node[];
      edges: Edge[];
      viewport: Viewport;
    };

    // Parse Flow Variables Object
    const flowVarObjs = JSON.parse(data?.flowVariablesObject ?? JSON.stringify([]));

    if (flow) {
      // Set nodes and edges
      setNodes(normalizeLegacySubFlowNodes(flow?.nodes));
      setEdges(flow?.edges);

      setFlowVariablesObject(flowVarObjs || []);
      //set viewport state for react flow oject ext(only for reference its not for ReactFLow)
      setViewportState(flow.viewport);
      // Fit view (never zoom below 100% so nodes stay readable)
      setTimeout(() => {
        fitView({ duration: ZOOM_ANIMATION_DURATION, minZoom: 1 });
      }, ZOOM_ANIMATION_DURATION);
    } else {
      setNodes([]);
      setEdges([]);
      setFlowVariablesObject([]);
    }
  }, [data]);

  return { isLoading, isCloning };
};
