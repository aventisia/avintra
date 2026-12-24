import { EmptyState, LoadingSpinner } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { FlowTypesEnum } from "@avplatform/ui/enums";
import { WarningIcon } from "@phosphor-icons/react";
import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

import { useFetchFlowToLoad } from "@/features/react-flow/hooks/useFetchFlowToLoad";
import { useCurrentFlowStore } from "@/stores/current-flow-store";
import { useReactFlowViewStore } from "@/stores/react-flow-view-store";

import { ChatConversations } from "./ChatConversations";
import { VoiceConversations } from "./VoiceConversations";

/** Agent conversations page: chat agents show chat transcripts, voice agents show call logs. */
export const AgentConversations = () => {
  const [searchParams] = useSearchParams();
  const flowId = searchParams.get("f");
  const { flowData, isError, refetch } = useFetchFlowToLoad();
  const currentFlow = useCurrentFlowStore((state) => state.currentFlow);
  const setVersionMeta = useReactFlowViewStore((state) => state.setVersionMeta);

  const isReady =
    !!flowData && currentFlow.id === flowData.id && currentFlow.versionId === flowData.versionId;
  const flowType =
    flowData?.type ?? (flowId && currentFlow.id === flowId ? currentFlow.type : undefined);

  useEffect(() => {
    if (!isReady) return;
    setVersionMeta({
      name: currentFlow.name,
      versionNumber: currentFlow.versionNumber,
    });
  }, [currentFlow.name, currentFlow.versionNumber, isReady, setVersionMeta]);

  if (isError) {
    return (
      <div className="flex h-full items-center justify-center">
        <EmptyState
          Icon={WarningIcon}
          primaryMessage="Could not load this agent"
          secondaryMessage="Check your connection and try again."
          action={
            <Button type="button" variant="outline" size="sm" onClick={() => void refetch()}>
              Retry
            </Button>
          }
        />
      </div>
    );
  }

  if (!isReady || flowType === undefined) {
    return (
      <div className="flex h-full items-center justify-center">
        <LoadingSpinner className="h-6 w-6 text-primary" />
      </div>
    );
  }

  return flowType === FlowTypesEnum.ChatAgent ? <ChatConversations /> : <VoiceConversations />;
};
