import { EmptyState } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";
import { WarningIcon } from "@phosphor-icons/react";

type AgentLoadErrorProps = {
  onRetry: () => void;
};

export const AgentLoadError = ({ onRetry }: AgentLoadErrorProps) => (
  <div className="flex h-full items-center justify-center">
    <EmptyState
      Icon={WarningIcon}
      primaryMessage="Could not load this agent"
      secondaryMessage="Check your connection and try again."
      action={
        <Button type="button" variant="outline" size="sm" onClick={onRetry}>
          Retry
        </Button>
      }
    />
  </div>
);
