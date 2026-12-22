import { ResendCodeButton } from "@avplatform/ui/buttons";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { useId } from "react";
import { createPortal } from "react-dom";

import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { StatusLine } from "@/components/card-dialog/StatusLine";

import type { AuthenticatorSetupDto } from "../../dtos/authenticator-setup.dto";
import { useTwoFactorCodeForm } from "../../hooks/useTwoFactorCodeForm.hook";
import { useStartTwoFactorSetup } from "../../hooks/useTwoFactorMutations.hook";
import type { AccountTabProps } from "../../types/account-tab.type";
import { TwoFactorCodeForm } from "./TwoFactorCodeForm";

type SetupStepUpViewProps = AccountTabProps & {
  verificationCodeId: string | null;
  onResend: () => void;
  isResendPending: boolean;
  onCancel: () => void;
  onStarted: (setup: AuthenticatorSetupDto) => void;
};

export const SetupStepUpView = ({
  verificationCodeId,
  onResend,
  isResendPending,
  footerSlot,
  onCancel,
  onStarted,
}: SetupStepUpViewProps) => {
  const form = useTwoFactorCodeForm();
  const formId = useId();
  const email = useUserSessionStore((state) => state.userSession?.email);
  const { startSetup, isStartSetupPending, setupError, resetSetupError } = useStartTwoFactorSetup();

  const handleSubmit = (code: string) => {
    if (!verificationCodeId) return;
    resetSetupError();
    startSetup(
      { verificationCodeId, secretCode: code },
      {
        onSuccess: ({ data }) => {
          if (!data) return;
          onStarted(data);
        },
      },
    );
  };

  return (
    <>
      <div className="space-y-4">
        <div>
          <p className="text-[13px] font-semibold text-ink">Set up authenticator</p>
          <p className="mt-1 text-[12px] text-muted-foreground">
            Enter the 6-digit code we sent to {email ?? "your email"} to start setting up your
            authenticator app.
          </p>
        </div>

        <div>
          <p className="mb-2 text-[12.5px] font-semibold text-ink-2">Email code</p>
          <TwoFactorCodeForm
            form={form}
            formId={formId}
            onSubmit={handleSubmit}
            errorMessage={setupError}
            disabled={isStartSetupPending}
          />
        </div>

        <p className="flex flex-wrap items-center gap-x-1.5 text-[12px] text-muted-foreground">
          Didn't get it?
          <ResendCodeButton
            key={verificationCodeId ?? "setup-email-code"}
            isPending={isResendPending}
            disabled={isResendPending}
            resendCodeFn={onResend}
          />
        </p>
      </div>

      {footerSlot &&
        createPortal(
          <>
            <StatusLine tone="idle">Confirm your email to continue</StatusLine>
            <div className="flex shrink-0 items-center gap-2">
              <CardDialogButton onClick={onCancel} disabled={isStartSetupPending}>
                Cancel
              </CardDialogButton>
              <CardDialogButton
                type="submit"
                form={formId}
                variant="primary"
                disabled={isStartSetupPending || !verificationCodeId}
                isBusy={isStartSetupPending}
              >
                {isStartSetupPending ? "Checking" : "Continue"}
              </CardDialogButton>
            </div>
          </>,
          footerSlot,
        )}
    </>
  );
};
