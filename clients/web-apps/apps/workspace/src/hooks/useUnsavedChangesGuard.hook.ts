import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { useAlertDialogStore } from "@avplatform/ui/stores";
import { useEffect, useRef } from "react";
import { useBlocker } from "react-router-dom";

/**
 * Asks "Discard changes?" before navigating away while `isDirty`. Returns `allowLeave`, which
 * lets the next navigation through without asking.
 */
export const useUnsavedChangesGuard = (isDirty: boolean) => {
  const { showDefaultAlertDialog } = useShowAlertHandler();
  const isAlertDialogOpen = useAlertDialogStore((state) => state.isAlertDialogOpen);
  const isLeavingOnPurpose = useRef(false);
  const isConfirmed = useRef(false);
  const isAskShown = useRef(false);
  const showAlertRef = useRef(showDefaultAlertDialog);
  showAlertRef.current = showDefaultAlertDialog;

  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      isDirty && !isLeavingOnPurpose.current && currentLocation.pathname !== nextLocation.pathname,
  );
  const blockerRef = useRef(blocker);
  blockerRef.current = blocker;

  useEffect(() => {
    if (!isDirty) return;
    const askBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", askBeforeUnload);
    return () => window.removeEventListener("beforeunload", askBeforeUnload);
  }, [isDirty]);

  useEffect(() => {
    if (blockerRef.current.state !== "blocked" || isAskShown.current) return;
    isConfirmed.current = false;
    isAskShown.current = true;
    showAlertRef.current({
      alertType: "unsaved",
      confirmActionFn: () => {
        isConfirmed.current = true;
        blockerRef.current.proceed?.();
      },
    });
  }, [blocker.state]);

  // IMPORTANT NOTE: the alert has no cancel callback, so a dismissed alert is detected by it closing
  // without a confirmation; the blocker is then reset so the page stays usable.
  useEffect(() => {
    if (isAlertDialogOpen || !isAskShown.current) return;
    isAskShown.current = false;
    if (!isConfirmed.current && blockerRef.current.state === "blocked") {
      blockerRef.current.reset();
    }
  }, [isAlertDialogOpen]);

  return {
    allowLeave: () => {
      isLeavingOnPurpose.current = true;
    },
  };
};
