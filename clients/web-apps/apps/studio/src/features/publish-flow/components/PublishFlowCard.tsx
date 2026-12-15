import type { IHttpResponse } from "@avplatform/ui/dtos";
import { IconTile } from "@avplatform/ui/icon-tile";
import { RocketIcon } from "@phosphor-icons/react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { StatusLine } from "@/components/card-dialog/StatusLine";
import { DATA_QUERY_KEY } from "@/features/flow-versions/constants";
import { getFlowPublicationStatus } from "@/features/react-flow/apis/react-flow-apis";
import {
  PUBLISH_VERIFY_BUDGET_MS,
  PUBLISH_VERIFY_DELAYS_MS,
} from "@/features/react-flow/constants/publish-flow.constant";
import type { PublishFlowDto } from "@/features/react-flow/dtos/publish-flow";

import { usePublishProgress } from "../hooks/usePublishProgress.hook";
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
  publish,
}: PublishFlowCardProps) => {
  const [status, setStatus] = useState<PublishCardStatus>("confirm");
  const [failureMessage, setFailureMessage] = useState<string | null>(null);
  const [isVerifying, setIsVerifying] = useState(false);
  const queryClient = useQueryClient();
  const isOpenRef = useRef(isOpen);
  const isMountedRef = useRef(true);
  const publishAttemptRef = useRef(0);
  const flowTypeRef = useRef<{ flowId: string; type?: string }>({ flowId, type: flowType });
  const { events, isUnavailable, reset } = usePublishProgress({
    flowVersionId,
    // Keep receiving after a failure: the HTTP error can beat the SignalR failed event.
    enabled: isOpen && status !== "success",
  });

  useEffect(() => {
    isOpenRef.current = isOpen;
  }, [isOpen]);

  useEffect(() => {
    if (flowType) flowTypeRef.current = { flowId, type: flowType };
  }, [flowId, flowType]);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    publishAttemptRef.current += 1;
    if (!isOpen) return;
    setStatus("confirm");
    setFailureMessage(null);
    setIsVerifying(false);
    reset();
  }, [flowVersionId, isOpen, reset]);

  const timeline = useMemo(
    () => buildPublishTimeline(events, { isPublished: status === "success" }),
    [events, status],
  );

  const verifyPublishedOutcome = async (attempt: number) => {
    const deadline = Date.now() + PUBLISH_VERIFY_BUDGET_MS;

    for (let check = 0; check <= PUBLISH_VERIFY_DELAYS_MS.length; check++) {
      if (!isMountedRef.current || !isOpenRef.current || attempt !== publishAttemptRef.current) {
        return false;
      }
      if (Date.now() >= deadline) break;

      const isPublished = await getFlowPublicationStatus(flowId, flowVersionId);
      if (isPublished === true) return true;

      const delay = PUBLISH_VERIFY_DELAYS_MS[check];
      if (delay === undefined) break;
      const remaining = deadline - Date.now();
      if (remaining <= 0) break;
      await new Promise((resolve) => setTimeout(resolve, Math.min(delay, remaining)));
    }

    return false;
  };

  const handlePublishError = async (error: unknown, attempt: number) => {
    if (!isMountedRef.current || attempt !== publishAttemptRef.current) return;

    // The request can fail in the browser just after the server saved the published flag.
    if (isPublishOutcomeUnknownError(error)) {
      setIsVerifying(true);
      const isPublished = await verifyPublishedOutcome(attempt);
      if (!isMountedRef.current || !isOpenRef.current || attempt !== publishAttemptRef.current) {
        return;
      }
      setIsVerifying(false);

      if (isPublished) {
        // The mutation's onSuccess never ran, so refresh what it would have updated.
        void queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
        void queryClient.invalidateQueries({ queryKey: ["flow", flowId, flowVersionId] });
        setStatus("success");
        return;
      }
    }

    if (attempt !== publishAttemptRef.current) return;
    setStatus("failed");
    setFailureMessage(getPublishFailureMessage(error));
  };

  const handlePublish = () => {
    const attempt = ++publishAttemptRef.current;
    setStatus("publishing");
    setFailureMessage(null);
    setIsVerifying(false);
    reset();

    publish(
      {
        flowId,
        id: flowVersionId,
        isPublished: true,
        type:
          flowType ??
          (flowTypeRef.current.flowId === flowId ? flowTypeRef.current.type : undefined),
      },
      {
        onSuccess: () => {
          if (attempt === publishAttemptRef.current) setStatus("success");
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
