import { LoadingSpinner } from "@avplatform/ui";
import { FlowTypesEnum } from "@avplatform/ui/enums";
import { useQueryClient } from "@tanstack/react-query";
import { Suspense, lazy, useCallback, useEffect, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { useShallow } from "zustand/react/shallow";

import { AC_QUERY_KEY } from "@/features/available-credits/available-credits-constants.ee";
import { useAgentEditLock } from "@/features/collaboration/hooks/useAgentEditLock.hook";
import { useCollaboration } from "@/features/collaboration/hooks/useCollaboration";
import { VoiceAgentStudio } from "@/features/voice-builder";
import { useHistoryTracker } from "@/hooks/useHistoryTracker";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/react-toolkit/ui/resizable";
import { useCurrentFlowStore } from "@/stores/current-flow-store";
import { setCollaborationBroadcasters, useReactFlowExtStore } from "@/stores/react-flow-ext-store";

import { useDefaultActions } from "../hooks/useDefaultActions";
import { useFetchConfigKeys } from "../hooks/useFetchConfigKeys";
import { useFetchFlowToLoad } from "../hooks/useFetchFlowToLoad";
import { useVoiceIntroduction } from "../hooks/useVoiceIntroduction.hook";
import { isSingleNodeAgentFlow } from "../utils/single-node-agent-flow.util";
import { getVoiceAgentEngineMode } from "../utils/voice-agent-graph.util";
import { AgentLoadError } from "./AgentLoadError";
import { ChatAgentSetup } from "./ChatAgentSetup";
import { ReactFlowDialogWrapper } from "./ReactFlowDialogWrapper";
import { StudioTestChat } from "./StudioTestChat";

const FlowCanvas = lazy(() =>
  import("./FlowCanvas").then((module) => ({ default: module.FlowCanvas })),
);

/**
 * A custom extension of the ReactFlow component.
 */
export const ReactFlowExt = () => {
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const flowId = searchParams.get("f");

  // Get ReactFlowExt store state & actions
  const { nodes, flowType: storedFlowType } = useReactFlowExtStore(
    useShallow((state) => ({
      nodes: state.nodes,
      flowType: state.flowType,
    })),
  );

  // Get global store state and actions
  const { currentFlow, isVersionTransitioning } = useCurrentFlowStore(
    useShallow((state) => ({
      currentFlow: state.currentFlow,
      isVersionTransitioning: state.isVersionTransitioning,
    })),
  );

  // Collaboration: presence, locking, and real-time edit broadcast.
  const {
    acquireLock,
    refreshLock,
    releaseLock,
    broadcastNodeChange,
    broadcastEdgeChange,
    broadcastGraphChange,
  } = useCollaboration();

  // Register the store's broadcasters so local edits reach other collaborators.
  useEffect(() => {
    setCollaborationBroadcasters(broadcastNodeChange, broadcastEdgeChange, broadcastGraphChange);
    return () => setCollaborationBroadcasters(null, null);
  }, [broadcastNodeChange, broadcastEdgeChange, broadcastGraphChange]);

  useHistoryTracker(); // Initialize background tracking

  const { isLoading: isFlowQueryLoading, flowData, isError, refetch } = useFetchFlowToLoad();

  useFetchConfigKeys();

  const recommendActions = useDefaultActions();
  const voiceIntroMessages = useVoiceIntroduction();
  const testPanelActions = recommendActions?.defaultActions ?? [];

  // Chat Agent streaming consumes credits per message; refresh the header
  // balance the moment a chat request completes so it updates without reload.
  const handleChatRequestComplete = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: AC_QUERY_KEY });
  }, [queryClient]);

  const isHydrated =
    !!flowData && currentFlow.id === flowData.id && currentFlow.versionId === flowData.versionId;
  const isSameFlowLoading =
    !flowData && !!flowId && currentFlow.id === flowId && isFlowQueryLoading;
  const flowType =
    flowData?.type ?? (flowId && currentFlow.id === flowId ? storedFlowType : undefined);
  const isLoading = isFlowQueryLoading || isVersionTransitioning;

  useAgentEditLock({
    enabled: isHydrated && flowType !== undefined && isSingleNodeAgentFlow(flowType),
    canEdit: currentFlow.accessType !== "View" && !currentFlow.isPublished,
    flowVersionId: currentFlow.versionId,
    acquireLock,
    refreshLock,
    releaseLock,
  });

  const engineMode = useMemo(
    () => (flowType === FlowTypesEnum.VoiceAgent ? getVoiceAgentEngineMode(nodes) : undefined),
    [flowType, nodes],
  );

  // Model label for the always-visible single-node agent test panel, read from the
  // AI node's model config so the tester knows what is being exercised.
  const chatModel = useMemo(() => {
    if (flowType !== FlowTypesEnum.ChatAgent && flowType !== FlowTypesEnum.VoiceAgent)
      return undefined;
    const aiNode = nodes.find((node) => node.type === "aiNode");
    const inputs = (
      aiNode?.data as { inputs?: Array<{ key?: string; value?: unknown }> } | undefined
    )?.inputs;
    const modelKey =
      engineMode === "realtime"
        ? "__ModelConfig__RealtimeVoice"
        : flowType === FlowTypesEnum.VoiceAgent
          ? "__ModelConfig__Voice"
          : "__ModelConfig__Conversation";
    const modelConfig = inputs?.find((input) => input.key === modelKey)?.value as
      { model?: unknown; provider?: unknown } | undefined;
    return typeof modelConfig?.model === "string"
      ? {
          model: modelConfig.model,
          provider: typeof modelConfig.provider === "string" ? modelConfig.provider : undefined,
        }
      : undefined;
  }, [engineMode, flowType, nodes]);
  const chatModelLabel = chatModel?.model;

  const isTestChatDisabled = currentFlow.isPublished === true;

  if (isError) {
    return <AgentLoadError onRetry={() => void refetch()} />;
  }

  if (!isHydrated && !isSameFlowLoading) {
    return (
      <div className="flex h-full items-center justify-center">
        <LoadingSpinner className="h-6 w-6 text-primary" />
      </div>
    );
  }

  if (flowType === undefined) {
    return (
      <div className="flex h-full items-center justify-center">
        <LoadingSpinner className="h-6 w-6 text-primary" />
      </div>
    );
  }

  if (flowType === FlowTypesEnum.VoiceAgent) {
    return (
      <VoiceAgentStudio isLoading={isLoading} engineMode={engineMode} modelLabel={chatModelLabel} />
    );
  }

  if (flowType === FlowTypesEnum.ChatAgent) {
    return (
      <ResizablePanelGroup orientation="horizontal" className="!bg-bg">
        <ResizablePanel
          defaultSize="60%"
          minSize="30%"
          maxSize="70%"
          className="overflow-hidden bg-surface"
        >
          <ChatAgentSetup isLoading={isLoading} />
          <ReactFlowDialogWrapper />
        </ResizablePanel>
        <ResizableHandle withHandle />
        <ResizablePanel defaultSize="40%" minSize="30%" maxSize="70%" className="overflow-hidden">
          <StudioTestChat
            flowVersionId={currentFlow.versionId}
            model={chatModel}
            defaultActions={testPanelActions}
            initialMessages={voiceIntroMessages}
            isLocked={isTestChatDisabled}
            lockedMessage="Testing is unavailable while this agent is published."
            onRequestComplete={handleChatRequestComplete}
          />
        </ResizablePanel>
      </ResizablePanelGroup>
    );
  }

  return (
    <Suspense
      fallback={
        <div className="flex h-full items-center justify-center">
          <LoadingSpinner className="h-6 w-6 text-primary" />
        </div>
      }
    >
      <FlowCanvas isLoading={isLoading} acquireLock={acquireLock} releaseLock={releaseLock} />
    </Suspense>
  );
};
