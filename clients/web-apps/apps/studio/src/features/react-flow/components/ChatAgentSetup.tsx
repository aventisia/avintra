import { LoadingSpinner } from "@avplatform/ui";
import { useEffect, useMemo } from "react";

import { FlowActionLockBanner, ViewOnlyBanner } from "@/features/collaboration";
import { DCPForm } from "@/features/dynamic-config-panel/components/DCPForm";
import { useDynamicConfigPanelStore } from "@/features/dynamic-config-panel/stores/dcp-store";
import { useReactFlowExtStore } from "@/stores/react-flow-ext-store";
import { type NodeDataType } from "@/types/node-data-type";

import { CHAT_AGENT_NODE_NAME } from "../utils/chat-agent-graph.util";

type ChatAgentSetupProps = {
  isLoading: boolean;
};

/** Chat agent build view: the agent's one node setup form, always open in place of the canvas. */
export const ChatAgentSetup = ({ isLoading }: ChatAgentSetupProps) => {
  const nodes = useReactFlowExtStore((state) => state.nodes);
  const openNodeConfig = useDynamicConfigPanelStore((state) => state.openNodeConfig);
  const closeNodeConfig = useDynamicConfigPanelStore((state) => state.closeNodeConfig);
  const openNodeId = useDynamicConfigPanelStore((state) => state.nodeId);

  const agentNode = useMemo(
    () => nodes.find((node) => node.data?.name === CHAT_AGENT_NODE_NAME),
    [nodes],
  );

  useEffect(() => {
    if (agentNode && agentNode.id !== openNodeId) {
      openNodeConfig(agentNode.id, agentNode.data as unknown as NodeDataType);
    }
  }, [agentNode, openNodeId, openNodeConfig]);

  useEffect(() => () => closeNodeConfig(), [closeNodeConfig]);

  return (
    <div className="relative flex h-full min-h-0 flex-col">
      {isLoading || !agentNode || openNodeId !== agentNode.id ? (
        <div className="flex h-full items-center justify-center">
          <LoadingSpinner label="Loading the agent" className="size-6 text-primary" />
        </div>
      ) : (
        <DCPForm />
      )}
      <div className="pointer-events-none absolute left-1/2 top-3 z-20 flex -translate-x-1/2 flex-col items-center gap-2">
        <FlowActionLockBanner />
        <ViewOnlyBanner />
      </div>
    </div>
  );
};
