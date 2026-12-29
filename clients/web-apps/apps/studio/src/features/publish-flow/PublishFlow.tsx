import { LoadingSpinner } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { FlowTypesEnum } from "@avplatform/ui/enums";
import { toast } from "@avplatform/ui/sonner";
import { Tooltip } from "@avplatform/ui/tooltip";
import { deepParse } from "@avplatform/ui/utils";
import { RocketIcon } from "@phosphor-icons/react";
import { useQueryClient } from "@tanstack/react-query";
import type { Edge, Node, Viewport } from "@xyflow/react";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import { FlowActionType } from "@/features/collaboration/dtos/collaboration-dtos";
import {
  broadcastFlowActionEvent,
  releasePublishActionIfActive,
} from "@/features/collaboration/hooks/useCollaboration";
import { useDirtyNodeConfigGuard } from "@/features/dynamic-config-panel/hooks/useDirtyNodeConfigGuard";
import {
  formatPendingSections,
  getManagerTargetsFromFlowObject,
  getUnpublishedManagerNames,
  getVoiceAgentOptions,
  useManagerAgentCatalog,
  useVoicePendingChecks,
} from "@/features/voice-builder";

import { LoadFlowDto } from "../react-flow/dtos/load-flow-dto";
import { usePublishFlowMutation } from "../react-flow/hooks/usePublishFlow";
import { useSaveFlow } from "../react-flow/hooks/useSaveFlow";
import { validateChatAgentGraph } from "../react-flow/utils/chat-agent-graph.util";
import {
  validateVoiceAgentConversation,
  validateVoiceAgentGraph,
} from "../react-flow/utils/voice-agent-graph.util";
import { PublishFlowCard } from "./components/PublishFlowCard";

const parseFlowObject = (reactFlowObject: string) =>
  deepParse(reactFlowObject) as unknown as {
    nodes: Node[];
    edges: Edge[];
    viewport: Viewport;
  };

const PublishFlow = () => {
  const { search } = useLocation();

  const params = new URLSearchParams(search);
  const flowId = params.get("f") ?? undefined;
  const versionId = params.get("v") ?? undefined;

  const queryClient = useQueryClient();

  const flowQueryKey = ["flow", flowId, versionId];
  const getCachedFlow = () => queryClient.getQueryData<{ data: LoadFlowDto }>(flowQueryKey)?.data;

  const { mutate: publish, isPending, publishLocked } = usePublishFlowMutation();
  const { saveData } = useSaveFlow();
  const guardDirtyNodeConfig = useDirtyNodeConfigGuard();
  const [isPublishCardOpen, setIsPublishCardOpen] = useState(false);

  useEffect(() => () => releasePublishActionIfActive(), []);

  const closePublishCard = () => {
    setIsPublishCardOpen(false);
    releasePublishActionIfActive();
  };

  const voicePendingChecks = useVoicePendingChecks();

  const flowData = getCachedFlow();
  const managerTargets =
    flowData?.type === FlowTypesEnum.VoiceAgent
      ? getManagerTargetsFromFlowObject(flowData.reactFlowObject)
      : [];
  const { agents: managerAgents, refetch: refetchManagerAgents } = useManagerAgentCatalog(
    flowData?.type === FlowTypesEnum.VoiceAgent && managerTargets.length > 0,
  );
  const managerOptions = getVoiceAgentOptions(managerAgents, flowData?.id ?? flowId ?? "");
  const unpublishedManagerNames = getUnpublishedManagerNames(managerOptions, managerTargets);

  useEffect(() => {
    if (isPublishCardOpen && managerTargets.length > 0) void refetchManagerAgents();
  }, [isPublishCardOpen, managerTargets.length, refetchManagerAgents]);

  const flowTypeLabel = flowData?.type?.replace(/([a-z])([A-Z])/g, "$1 $2");
  const voiceBlocker =
    flowData?.type === FlowTypesEnum.VoiceAgent &&
    !flowData.isPublished &&
    voicePendingChecks.length > 0
      ? [
          `Finish ${formatPendingSections(voicePendingChecks)} to publish.`,
          voicePendingChecks[0].hint,
        ]
          .filter(Boolean)
          .join(" ")
      : null;
  const isDisabled =
    !flowData ||
    !versionId ||
    flowData.isPublished ||
    isPending ||
    isPublishCardOpen ||
    publishLocked ||
    !!voiceBlocker;

  const handlePublishClick = async () => {
    try {
      if (!(await saveData())) return;
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The flow could not be saved.");
      return;
    }

    const currentFlowData = getCachedFlow();
    if (!currentFlowData) return;

    if (currentFlowData.type === FlowTypesEnum.ChatAgent) {
      const flow = parseFlowObject(currentFlowData.reactFlowObject);

      const chatAgentError = validateChatAgentGraph(flow.nodes, flow.edges);

      if (chatAgentError) {
        toast.warning(chatAgentError);
        return;
      }
    }
    if (currentFlowData.type === FlowTypesEnum.VoiceAgent) {
      const flow = parseFlowObject(currentFlowData.reactFlowObject);

      const voiceAgentError =
        validateVoiceAgentGraph(flow.nodes, flow.edges) ??
        validateVoiceAgentConversation(flow.nodes);

      if (voiceAgentError) {
        toast.warning(voiceAgentError);
        return;
      }
    }

    // Notify collaborators that publishing is in progress so they cannot publish concurrently.
    broadcastFlowActionEvent(FlowActionType.Publish);
    setIsPublishCardOpen(true);
  };

  const publishButton = (
    <Button
      variant="default"
      size="sm"
      disabled={isDisabled}
      className="gap-1.5"
      onClick={() => void guardDirtyNodeConfig(handlePublishClick)}
    >
      {isPending ? (
        <LoadingSpinner className="size-3.5 shrink-0" />
      ) : (
        <RocketIcon className="size-3.5 shrink-0" />
      )}
      Publish
    </Button>
  );

  const publishCard = (
    <PublishFlowCard
      isOpen={isPublishCardOpen}
      onClose={closePublishCard}
      flowId={flowId ?? ""}
      flowVersionId={versionId ?? ""}
      flowType={flowData?.type}
      flowTypeLabel={flowTypeLabel}
      unpublishedManagerNames={unpublishedManagerNames}
      publish={publish}
    />
  );

  if (!voiceBlocker) {
    return (
      <>
        {publishButton}
        {publishCard}
      </>
    );
  }

  return (
    <>
      <Tooltip content={voiceBlocker} side="left">
        <span
          tabIndex={0}
          className="inline-flex rounded-md focus-visible:shadow-focus focus-visible:outline-none"
        >
          {publishButton}
        </span>
      </Tooltip>
      {publishCard}
    </>
  );
};

export { PublishFlow };
