import { Skeleton } from "@avplatform/ui";
import { toast } from "@avplatform/ui/sonner";
import { useState } from "react";
import { createPortal } from "react-dom";

import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { StatusLine } from "@/components/card-dialog/StatusLine";

import type { AuthenticatorSetupDto } from "../../dtos/authenticator-setup.dto";
import {
  useSendTwoFactorEmailCode,
  useSendTwoFactorSetupEmailCode,
} from "../../hooks/useTwoFactorMutations.hook";
import { useTwoFactorStatus } from "../../hooks/useTwoFactorStatus.hook";
import type { AccountTabProps } from "../../types/account-tab.type";
import { getTwoFactorStatusCopy } from "../../utils/two-factor-status.util";
import { AuthenticatorSetupView } from "./AuthenticatorSetupView";
import { ReplaceAuthenticatorView } from "./ReplaceAuthenticatorView";
import { SetupStepUpView } from "./SetupStepUpView";
import { TurnOffTwoFactorView } from "./TurnOffTwoFactorView";

type TwoFactorView = "status" | "setup-step-up" | "setup" | "replace" | "turn-off";

export const TwoFactorTab = ({ footerSlot }: AccountTabProps) => {
  const [view, setView] = useState<TwoFactorView>("status");
  const [setup, setSetup] = useState<AuthenticatorSetupDto | null>(null);
  const [isReplacement, setIsReplacement] = useState(false);
  const [verificationCodeId, setVerificationCodeId] = useState<string | null>(null);

  const { status, isLoading, isError, refetch } = useTwoFactorStatus();
  const { sendEmailCode, isSendingEmailCode } = useSendTwoFactorEmailCode();
  const { sendSetupEmailCode, isSendingSetupEmailCode } = useSendTwoFactorSetupEmailCode();

  const showStatus = () => {
    setSetup(null);
    setIsReplacement(false);
    setVerificationCodeId(null);
    setView("status");
  };

  const handleStartSetup = () => {
    sendSetupEmailCode(undefined, {
      onSuccess: ({ data }) => {
        if (!data?.verificationCodeId) {
          toast.error("Something went wrong. Please try again.");
          return;
        }
        setVerificationCodeId(data.verificationCodeId);
        setIsReplacement(false);
        setView("setup-step-up");
      },
    });
  };

  const handleResendSetupCode = () => {
    sendSetupEmailCode(undefined, {
      onSuccess: ({ data }) => {
        if (!data?.verificationCodeId) {
          toast.error("Something went wrong. Please try again.");
          return;
        }
        setVerificationCodeId(data.verificationCodeId);
        toast.success("We sent a new code to your email.", { className: "sonner-toaster-sm" });
      },
    });
  };

  const handleStartedSetup = (nextSetup: AuthenticatorSetupDto) => {
    setSetup(nextSetup);
    setIsReplacement(false);
    setView("setup");
  };

  const handleStartedReplacement = (nextSetup: AuthenticatorSetupDto) => {
    setSetup(nextSetup);
    setIsReplacement(true);
    setView("setup");
  };

  const handleOpenTurnOff = () => {
    if (!status) return;
    if (status.authenticatorEnrolled) {
      setView("turn-off");
      return;
    }

    sendEmailCode(undefined, {
      onSuccess: ({ data }) => {
        if (!data?.verificationCodeId) {
          toast.error("Something went wrong. Please try again.");
          return;
        }
        setVerificationCodeId(data.verificationCodeId);
        setView("turn-off");
      },
    });
  };

  const handleResendTurnOffCode = () => {
    sendEmailCode(undefined, {
      onSuccess: ({ data }) => {
        if (!data?.verificationCodeId) {
          toast.error("Something went wrong. Please try again.");
          return;
        }
        setVerificationCodeId(data.verificationCodeId);
        toast.success("We sent a new code to your email.", { className: "sonner-toaster-sm" });
      },
    });
  };

  if (view === "setup-step-up") {
    return (
      <SetupStepUpView
        verificationCodeId={verificationCodeId}
        onResend={handleResendSetupCode}
        isResendPending={isSendingSetupEmailCode}
        footerSlot={footerSlot}
        onCancel={showStatus}
        onStarted={handleStartedSetup}
      />
    );
  }

  if (view === "setup" && setup) {
    return (
      <AuthenticatorSetupView
        setup={setup}
        isReplacement={isReplacement}
        footerSlot={footerSlot}
        onDone={showStatus}
      />
    );
  }

  if (view === "replace") {
    return (
      <ReplaceAuthenticatorView
        footerSlot={footerSlot}
        onCancel={showStatus}
        onStarted={handleStartedReplacement}
      />
    );
  }

  if (view === "turn-off" && status) {
    return (
      <TurnOffTwoFactorView
        hasAuthenticator={status.authenticatorEnrolled}
        verificationCodeId={verificationCodeId}
        onResend={handleResendTurnOffCode}
        isResendPending={isSendingEmailCode}
        footerSlot={footerSlot}
        onDone={showStatus}
      />
    );
  }

  if (isLoading) {
    return (
      <>
        <div className="space-y-3">
          <Skeleton className="h-16" />
          <Skeleton className="h-9" />
        </div>
        {footerSlot &&
          createPortal(
            <StatusLine tone="idle">Loading two-factor settings</StatusLine>,
            footerSlot,
          )}
      </>
    );
  }

  if (isError || !status) {
    return (
      <>
        <p className="text-body-sm text-muted-foreground">
          Couldn't load your two-factor settings. Close and reopen to try again.
        </p>
        {footerSlot &&
          createPortal(
            <>
              <StatusLine tone="error">Two-factor settings unavailable</StatusLine>
              <CardDialogButton onClick={() => void refetch()}>Try again</CardDialogButton>
            </>,
            footerSlot,
          )}
      </>
    );
  }

  const copy = getTwoFactorStatusCopy(status);
  const isBusy = isSendingSetupEmailCode || isSendingEmailCode;
  const tone = status.workspaceRequiresTwoFactor
    ? "pending"
    : status.twoFactorEnabled
      ? "open"
      : "idle";

  return (
    <>
      <div className="rounded-md bg-sunken/80 px-3.5 py-3 ring-1 ring-line">
        <p className="text-[12px] text-muted-foreground">Status</p>
        <p className="text-[13px] font-semibold text-ink">{copy.label}</p>
        <p className="mt-1 text-[12px] text-muted-foreground">{copy.description}</p>
      </div>

      {footerSlot &&
        createPortal(
          <>
            <StatusLine tone={tone}>{copy.footer}</StatusLine>
            <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
              {status.twoFactorEnabled && !status.workspaceRequiresTwoFactor && (
                <CardDialogButton
                  onClick={handleOpenTurnOff}
                  disabled={isBusy}
                  isBusy={isSendingEmailCode}
                >
                  Turn off two-factor
                </CardDialogButton>
              )}
              {status.authenticatorEnrolled ? (
                <CardDialogButton
                  variant="primary"
                  onClick={() => setView("replace")}
                  disabled={isBusy}
                >
                  Change authenticator
                </CardDialogButton>
              ) : (
                <CardDialogButton
                  variant="primary"
                  onClick={handleStartSetup}
                  disabled={isBusy}
                  isBusy={isSendingSetupEmailCode}
                >
                  {isSendingSetupEmailCode ? "Sending code" : "Set up authenticator"}
                </CardDialogButton>
              )}
            </div>
          </>,
          footerSlot,
        )}
    </>
  );
};
