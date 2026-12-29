import { EmptyState, LoadingSpinner } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { FlowTypesEnum } from "@avplatform/ui/enums";
import { cn } from "@avplatform/ui/lib";
import { deepParse } from "@avplatform/ui/utils";
import type { Edge, Node } from "@xyflow/react";
import { useEffect, useMemo, useState } from "react";
import { useShallow } from "zustand/react/shallow";

import { LEFT_DOCK_CANVAS_CLASS } from "@/components/panel/left-dock-panel.constant";
import { usePanelStore } from "@/components/panel/stores/panel-store";
import { DCPForm, useDynamicConfigPanelStore } from "@/features/dynamic-config-panel";
import {
  CHAT_AGENT_NODE_NAME,
  normalizeChatAgentGraph,
} from "@/features/react-flow/utils/chat-agent-graph.util";
import {
  VOICE_AGENT_NODE_NAME,
  normalizeVoiceAgentGraph,
} from "@/features/react-flow/utils/voice-agent-graph.util";
import { VoiceBuilderForm } from "@/features/voice-builder";
import { useReactFlowViewStore } from "@/stores/react-flow-view-store";
import type { NodeDataType } from "@/types/node-data-type";

import { PANEL_ID } from "../constants";
import { useFetchVersionHistoryList } from "../hooks/useFetchVersionHistoryList";
import { useVersionHistoryDetail } from "../hooks/useVersionHistoryDetail.hook";
import { useVersionHistoryQueryParams } from "../hooks/useVersionHistoryQueryParams";
import { groupSettingsHistoryByDay } from "../utils/settings-history.util";
import { VersionHistorySettingsPanel } from "./version-history-panel/VersionHistorySettingsPanel";

type AgentSettingsHistoryProps = {
  flowType: FlowTypesEnum;
};

const extractAgentNode = (
  reactFlowObject: string | null | undefined,
  flowType: FlowTypesEnum,
): { id: string; data: NodeDataType } | null => {
  try {
    const flow = deepParse(reactFlowObject ?? JSON.stringify({ nodes: [], edges: [] })) as {
      nodes?: Node[];
      edges?: Edge[];
    };
    const nodes = flow.nodes ?? [];
    const edges = flow.edges ?? [];
    const graph =
      flowType === FlowTypesEnum.ChatAgent
        ? normalizeChatAgentGraph(nodes, edges)
        : normalizeVoiceAgentGraph(nodes, edges);
    const nodeName =
      flowType === FlowTypesEnum.ChatAgent ? CHAT_AGENT_NODE_NAME : VOICE_AGENT_NODE_NAME;
    const node = graph.nodes.find((candidate) => candidate.data?.name === nodeName);
    if (!node?.data) return null;
    return { id: node.id, data: node.data as NodeDataType };
  } catch {
    return null;
  }
};

const clearNodeConfigContext = () => {
  const store = useDynamicConfigPanelStore.getState();
  store.setFlushForm(undefined);
  store.setFlushPendingFieldEdits(undefined);
  store.setIsFormDirty(false);
  store.setShowViewer(false);
  store.closeNodeConfig();
  useDynamicConfigPanelStore.setState({
    nodeId: undefined,
    nodeData: undefined,
    nodeLabel: undefined,
    selectedTab: "",
  });
};

/** Read-only saved settings for Chat and Voice agents with the Change history list beside them. */
export const AgentSettingsHistory = ({ flowType }: AgentSettingsHistoryProps) => {
  const { historyId, setHistoryId } = useVersionHistoryQueryParams();
  const {
    data: historyList,
    isLoading: isLoadingHistory,
    isError: isHistoryError,
    refetch: refetchHistory,
  } = useFetchVersionHistoryList();
  const {
    data: detail,
    isLoading: isLoadingDetail,
    isError: isDetailError,
    refetch: refetchDetail,
  } = useVersionHistoryDetail(historyId ?? undefined);
  const [boundHistoryId, setBoundHistoryId] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);

  const { openPanel, closePanel } = usePanelStore(
    useShallow((state) => ({
      openPanel: state.openPanel,
      closePanel: state.closePanel,
    })),
  );

  useEffect(() => {
    openPanel(PANEL_ID, "left");
    clearNodeConfigContext();
    return () => {
      closePanel(PANEL_ID);
      clearNodeConfigContext();
    };
  }, [closePanel, openPanel]);

  const groupedHistory = groupSettingsHistoryByDay(historyList?.data);

  useEffect(() => {
    if (historyId) return;
    const firstId = groupedHistory[0]?.entries[0]?.id;
    if (firstId) setHistoryId(firstId);
  }, [groupedHistory, historyId, setHistoryId]);

  useEffect(() => {
    if (!detail) return;
    useReactFlowViewStore.getState().setVersionMeta({
      name: detail.flowName ?? "",
      versionNumber: detail.versionNumber ?? 0,
    });
  }, [detail]);

  // IMPORTANT NOTE: moving between history entries must clear the previous entry's node
  // binding before the next one loads, so a slow or empty change never shows stale settings.
  useEffect(() => {
    clearNodeConfigContext();
    setBoundHistoryId(null);
  }, [historyId, flowType]);

  const agentNode = useMemo(
    () => (detail ? extractAgentNode(detail.reactFlowObject, flowType) : null),
    [detail, flowType],
  );

  useEffect(() => {
    if (!detail || !historyId) return;
    if (!agentNode) {
      clearNodeConfigContext();
      setBoundHistoryId(null);
      return;
    }
    const store = useDynamicConfigPanelStore.getState();
    store.setNodeId(agentNode.id);
    store.setNodeData(agentNode.data);
    setBoundHistoryId(historyId);
  }, [agentNode, detail, flowType, historyId]);

  const isBound = Boolean(historyId) && boundHistoryId === historyId;
  const hasHistoryEntries = groupedHistory.length > 0;

  const renderContent = () => {
    if (isHistoryError) {
      return (
        <EmptyState
          primaryMessage="Could not load change history"
          secondaryMessage="Check your connection and try again."
          action={
            <Button type="button" variant="outline" size="sm" onClick={() => void refetchHistory()}>
              Retry
            </Button>
          }
        />
      );
    }

    if (isDetailError) {
      return (
        <EmptyState
          primaryMessage="Could not load this change"
          secondaryMessage="Check your connection and try again."
          action={
            <Button type="button" variant="outline" size="sm" onClick={() => void refetchDetail()}>
              Retry
            </Button>
          }
        />
      );
    }

    if (!historyId) {
      if (isLoadingHistory || hasHistoryEntries) {
        return (
          <div className="flex h-full items-center justify-center">
            <LoadingSpinner label="Loading agent settings" className="size-6 text-primary" />
          </div>
        );
      }
      return (
        <EmptyState
          primaryMessage="No change history yet"
          secondaryMessage="Saved changes to this agent will appear here."
        />
      );
    }

    if (isLoadingDetail) {
      return (
        <div className="flex h-full items-center justify-center">
          <LoadingSpinner label="Loading agent settings" className="size-6 text-primary" />
        </div>
      );
    }

    if (!detail) {
      return (
        <EmptyState
          primaryMessage="Could not load this change"
          secondaryMessage="Check your connection and try again."
          action={
            <Button type="button" variant="outline" size="sm" onClick={() => void refetchDetail()}>
              Retry
            </Button>
          }
        />
      );
    }

    if (!agentNode) {
      return (
        <EmptyState
          primaryMessage="No agent settings in this change"
          secondaryMessage="This saved version does not contain settings for this agent."
        />
      );
    }

    if (!isBound) {
      return (
        <div className="flex h-full items-center justify-center">
          <LoadingSpinner label="Loading agent settings" className="size-6 text-primary" />
        </div>
      );
    }

    if (flowType === FlowTypesEnum.ChatAgent) {
      return <DCPForm key={`${historyId}:${loadAttempt}`} readOnly />;
    }
    return (
      <VoiceBuilderForm
        key={`${historyId}:${loadAttempt}`}
        readOnly
        onRetry={() => setLoadAttempt((attempt) => attempt + 1)}
      />
    );
  };

  return (
    <>
      <div className={cn("relative h-full overflow-hidden bg-surface", LEFT_DOCK_CANVAS_CLASS)}>
        {renderContent()}
      </div>
      <VersionHistorySettingsPanel
        historyList={historyList?.data}
        isLoading={isLoadingHistory}
        isError={isHistoryError}
        onRetry={() => void refetchHistory()}
        selectedId={historyId ?? undefined}
        onSelect={setHistoryId}
      />
    </>
  );
};
