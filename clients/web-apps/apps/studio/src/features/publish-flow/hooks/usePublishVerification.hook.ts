import { useCallback, useEffect, useRef, useState } from "react";

import { getFlowPublicationStatus } from "@/features/react-flow/apis/react-flow-apis";
import {
  PUBLISH_VERIFY_BUDGET_MS,
  PUBLISH_VERIFY_DELAYS_MS,
} from "@/features/react-flow/constants/publish-flow.constant";

type UsePublishVerificationParams = {
  flowId: string;
  flowVersionId: string;
  isOpen: boolean;
};

type UsePublishVerificationReturn = {
  isVerifying: boolean;
  beginAttempt: () => number;
  isCurrentAttempt: (attempt: number) => boolean;
  verifyPublishedOutcome: (attempt: number) => Promise<boolean>;
};

/**
 * Counts publish attempts and, after a lost response, checks whether the version published anyway.
 */
export const usePublishVerification = ({
  flowId,
  flowVersionId,
  isOpen,
}: UsePublishVerificationParams): UsePublishVerificationReturn => {
  const [isVerifying, setIsVerifying] = useState(false);
  const isOpenRef = useRef(isOpen);
  const isMountedRef = useRef(true);
  const attemptRef = useRef(0);

  useEffect(() => {
    isOpenRef.current = isOpen;
  }, [isOpen]);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  // Opening the card or switching version abandons any attempt still in flight.
  useEffect(() => {
    attemptRef.current += 1;
    setIsVerifying(false);
  }, [flowVersionId, isOpen]);

  const isCurrentAttempt = useCallback(
    (attempt: number) =>
      isMountedRef.current && isOpenRef.current && attempt === attemptRef.current,
    [],
  );

  const beginAttempt = useCallback(() => {
    setIsVerifying(false);
    return ++attemptRef.current;
  }, []);

  const verifyPublishedOutcome = useCallback(
    async (attempt: number) => {
      if (!isCurrentAttempt(attempt)) return false;

      setIsVerifying(true);
      const deadline = Date.now() + PUBLISH_VERIFY_BUDGET_MS;
      let isPublished = false;

      for (let check = 0; check <= PUBLISH_VERIFY_DELAYS_MS.length; check++) {
        if (!isCurrentAttempt(attempt) || Date.now() >= deadline) break;

        isPublished = (await getFlowPublicationStatus(flowId, flowVersionId)) === true;
        if (isPublished) break;

        const delay = PUBLISH_VERIFY_DELAYS_MS[check];
        if (delay === undefined) break;
        const remaining = deadline - Date.now();
        if (remaining <= 0) break;
        await new Promise((resolve) => setTimeout(resolve, Math.min(delay, remaining)));
      }

      if (attempt === attemptRef.current) setIsVerifying(false);
      return isPublished;
    },
    [flowId, flowVersionId, isCurrentAttempt],
  );

  return { isVerifying, beginAttempt, isCurrentAttempt, verifyPublishedOutcome };
};
