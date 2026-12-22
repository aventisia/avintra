import type { IHttpResponse } from "@avplatform/ui/dtos";
import { IconTile } from "@avplatform/ui/icon-tile";
import { RocketIcon, WarningIcon } from "@phosphor-icons/react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { StatusLine } from "@/components/card-dialog/StatusLine";
import type { PublishFlowDto } from "@/features/react-flow/dtos/publish-flow";
import { refreshPublishedFlow } from "@/features/react-flow/hooks/usePublishFlow";

import { usePublishProgress } from "../hooks/usePublishProgress.hook";
import { usePublishVerification } from "../hooks/usePublishVerification.hook";
import {
  getPublishFailureMessage,
  isPublishOutcomeUnknownError,
} from "../utils/publish-error.util";
import { buildPublishTimeline } from "../utils/publish-steps.util";
import { PublishTimeline } from "./PublishTimeline";

type PublishCardStatus = "confirm" | "publishing" | "success" | "failed";

type PublishCallbacks = {
  onSuccess?: (response: IHttpResponse<boolean>) => void;
  onError?: (error: unknown) => void;
};

type PublishFlowCardProps = {
  isOpen: boolean;
  onClose: () => void;
  flowId: string;
  flowVersionId: string;
  flowType?: string;
  flowTypeLabel?: string;
  unpublishedManagerNames?: string[];
  publish: (variables: PublishFlowDto, callbacks: PublishCallbacks) => void;
};

/**
 * Publish confirmation and live timeline. The timeline observes the single backend publish
 * request; the only extra reads are the post-timeout status checks.
 */
export const PublishFlowCard = ({
  isOpen,
  onClose,
  flowId,
  flowVersionId,
  flowType,
  flowTypeLabel,
  unpublishedManagerNames = [],
  publish,
}: PublishFlowCardProps) => {
  const [status, setStatus] = useState<PublishCardStatus>("confirm");
  const [failureMessage, setFailureMessage] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const { isVerifying, beginAttempt, isCurrentAttempt, verifyPublishedOutcome } =
    usePublishVerification({ flowId, flowVersionId, isOpen });
  const { events, isUnavailable, reset } = usePublishProgress({
    flowVersionId,
    // Keep receiving after a failure: the HTTP error can beat the SignalR failed event.
    enabled: isOpen && status !== "success",
  });

  useEffect(() => {
    if (!isOpen) return;
    setStatus("confirm");
    setFailureMessage(null);
    reset();
  }, [flowVersionId, isOpen, reset]);

  const timeline = useMemo(
    () => buildPublishTimeline(events, { isPublished: status === "success" }),
    [events, status],
  );

  const handlePublishError = async (error: unknown, attempt: number) => {
    if (!isCurrentAttempt(attempt)) return;

    // The request can fail in the browser just after the server saved the published flag.
    if (isPublishOutcomeUnknownError(error)) {
      const isPublished = await verifyPublishedOutcome(attempt);
      if (!isCurrentAttempt(attempt)) return;

      if (isPublished) {
        // The mutation's onSuccess never ran, so refresh what it would have updated.
        refreshPublishedFlow(queryClient, flowId, flowVersionId);
        setStatus("success");
        return;
      }
    }

    setStatus("failed");
    setFailureMessage(getPublishFailureMessage(error));
  };

  const handlePublish = () => {
    const attempt = beginAttempt();
    setStatus("publishing");
    setFailureMessage(null);
    reset();

    publish(
      {
        flowId,
        id: flowVersionId,
        isPublished: true,
        type: flowType,
      },
      {
        onSuccess: () => {
          if (isCurrentAttempt(attempt)) setStatus("success");
        },
        onError: (error) => void handlePublishError(error, attempt),
      },
    );
  };

  const footer =
    status === "publishing" ? (
      <>
        <StatusLine tone="pending">
          {isVerifying
            ? "Still checking whether it published..."
            : isUnavailable
              ? "Live progress unavailable; still publishing"
              : "Publishing..."}
        </StatusLine>
        <CardDialogButton isBusy disabled>
          Publishing
        </CardDialogButton>
      </>
    ) : status === "success" ? (
      <>
        <StatusLine tone="open">Published</StatusLine>
        <CardDialogButton onClick={onClose}>Close</CardDialogButton>
      </>
    ) : status === "failed" ? (
      <>
        <StatusLine tone="error">Not published; retrying is safe</StatusLine>
        <div className="flex shrink-0 items-center gap-2">
          <CardDialogButton onClick={onClose}>Close</CardDialogButton>
          <CardDialogButton variant="primary" onClick={handlePublish}>
            Retry publish
          </CardDialogButton>
        </div>
      </>
    ) : (
      <>
        <StatusLine tone="idle">The agent is published only when every step passes</StatusLine>
        <div className="flex shrink-0 items-center gap-2">
          <CardDialogButton onClick={onClose}>Cancel</CardDialogButton>
          <CardDialogButton variant="primary" onClick={handlePublish}>
            Publish
          </CardDialogButton>
        </div>
      </>
    );

  return (
    <CardDialog
      isOpen={isOpen}
      onClose={onClose}
      isDismissLocked={status === "publishing"}
      widthClassName="w-[min(36rem,calc(100vw-2rem))]"
      mark={
        <IconTile
          Icon={RocketIcon}
          size="xl"
          className="size-12 rounded-lg text-primary-text [&>svg]:size-6"
        />
      }
      eyebrow="Publish"
      title={`Publish ${flowTypeLabel ?? "agent"}`}
      footer={footer}
    >
      <p className="mb-4 text-[13px] leading-5 text-ink-2">
        Publishing promotes this version to Production. Only the resource groups this agent uses are
        checked; nothing is published until the last step passes.
      </p>

      {status === "confirm" && unpublishedManagerNames.length > 0 && (
        <div
          role="status"
          className="mb-4 flex gap-2 rounded-md border border-warn/40 bg-warn/5 px-3 py-2 text-[12.5px] leading-5 text-ink"
        >
          <WarningIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warn" />
          <p>
            {unpublishedManagerNames.length === 1
              ? `Manager agent "${unpublishedManagerNames[0]}" is unpublished. Publishing this agent will still succeed, but calls cannot hand over to it until it is published.`
              : `These manager agents are unpublished: ${unpublishedManagerNames.join(", ")}. Publishing this agent will still succeed, but calls cannot hand over to them until they are published.`}
          </p>
        </div>
      )}

      {status === "failed" && failureMessage && (
        <div className="mb-4 rounded-md border border-bad/30 bg-bad/5 px-3 py-2 text-[12.5px] leading-5 text-bad">
          {failureMessage}
        </div>
      )}

      {status !== "confirm" && <PublishTimeline steps={timeline} />}

      {status === "success" && (
        <p className="mt-4 text-[12.5px] leading-5 text-ok">
          The agent is published and ready to run.
        </p>
      )}
    </CardDialog>
  );
};
