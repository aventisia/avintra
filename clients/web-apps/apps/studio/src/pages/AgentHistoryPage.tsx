import { EmptyState, LoadingSpinner } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { FlowTypesEnum } from "@avplatform/ui/enums";
import { WarningIcon } from "@phosphor-icons/react";
import { ReactFlowProvider } from "@xyflow/react";
import { Suspense, lazy } from "react";
import { useSearchParams } from "react-router-dom";

import { AppRedirectPage } from "@/components/layout/AppRedirectPage";
import { useActionSelectorData } from "@/features/action-selector/hooks/useActionSelectorData.hook";
import { useFetchFlowToLoad } from "@/features/react-flow/hooks/useFetchFlowToLoad";
import { AgentSettingsHistory, loadAgentHistoryView } from "@/features/version-history";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

const ReactFlowViewOnly = lazy(() =>
  loadAgentHistoryView().then((module) => ({ default: module.ReactFlowViewOnly })),
);

/**
 * Renders the AgentHistoryPage component.
 * @returns JSX element representing the AgentHistoryPage component.
 */
export const AgentHistoryPage = () => {
  // The read-only settings header resolves the subtitle and docs link from the catalog too.
  useActionSelectorData();

  const [searchParams] = useSearchParams();
  const flowId = searchParams.get("f");
  const { flowData, isError, refetch } = useFetchFlowToLoad();
  const currentFlow = useCurrentFlowStore((state) => state.currentFlow);

  const isHydrated =
    !!flowData && currentFlow.id === flowData.id && currentFlow.versionId === flowData.versionId;
  const flowType =
    flowData?.type ?? (flowId && currentFlow.id === flowId ? currentFlow.type : undefined);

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

  if (!isHydrated || flowType === undefined) {
    return (
      <div className="flex h-full items-center justify-center">
        <LoadingSpinner className="h-6 w-6 text-primary" />
      </div>
    );
  }

  if (flowType === FlowTypesEnum.ChatAgent || flowType === FlowTypesEnum.VoiceAgent) {
    return <AgentSettingsHistory flowType={flowType} />;
  }

  return (
    <Suspense fallback={<AppRedirectPage />}>
      <ReactFlowProvider>
        <ReactFlowViewOnly />
      </ReactFlowProvider>
    </Suspense>
  );
};
