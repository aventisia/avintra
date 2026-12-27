import { ResendCodeButton } from "@avplatform/ui/buttons";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { useId } from "react";
import { createPortal } from "react-dom";

import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { StatusLine } from "@/components/card-dialog/StatusLine";

import { useTwoFactorCodeForm } from "../../hooks/useTwoFactorCodeForm.hook";
import { useTurnOffTwoFactor } from "../../hooks/useTwoFactorMutations.hook";
import type { AccountTabProps } from "../../types/account-tab.type";
import { TwoFactorCodeForm } from "./TwoFactorCodeForm";

type TurnOffTwoFactorViewProps = AccountTabProps & {
  hasAuthenticator: boolean;
  verificationCodeId: string | null;
  onResend: () => void;
  isResendPending: boolean;
  onDone: () => void;
};

export const TurnOffTwoFactorView = ({
  hasAuthenticator,
  verificationCodeId,
  onResend,
  isResendPending,
  footerSlot,
  onDone,
}: TurnOffTwoFactorViewProps) => {
  const form = useTwoFactorCodeForm();
  const formId = useId();
  const email = useUserSessionStore((state) => state.userSession?.email);
  const { turnOff, isTurnOffPending, turnOffError, resetTurnOffError } = useTurnOffTwoFactor();

  const handleSubmit = (code: string) => {
    resetTurnOffError();
    turnOff(
      {
        secretCode: code,
        verificationCodeId: hasAuthenticator ? null : verificationCodeId,
      },
      { onSuccess: () => onDone() },
    );
  };

  return (
    <>
      <div className="space-y-4">
        <div>
          <p className="text-[13px] font-semibold text-ink">Turn off two-factor</p>
          <p className="mt-1 text-[12px] text-muted-foreground">
            {hasAuthenticator
              ? "Enter the 6-digit code from your authenticator app to turn off two-factor authentication."
              : `Enter the 6-digit code we sent to ${email ?? "your email"} to turn off two-factor authentication.`}
          </p>
        </div>

        <div>
          <p className="mb-2 text-[12.5px] font-semibold text-ink-2">
            {hasAuthenticator ? "Authenticator code" : "Email code"}
          </p>
          <TwoFactorCodeForm
            form={form}
            formId={formId}
            onSubmit={handleSubmit}
            errorMessage={turnOffError}
            disabled={isTurnOffPending}
          />
        </div>

        {!hasAuthenticator && (
          <p className="flex flex-wrap items-center gap-x-1.5 text-[12px] text-muted-foreground">
            Didn't get it?
            <ResendCodeButton
              key={verificationCodeId ?? "email-code"}
              isPending={isResendPending}
              disabled={isResendPending}
              resendCodeFn={onResend}
            />
          </p>
        )}
      </div>

      {footerSlot &&
        createPortal(
          <>
            <StatusLine tone="warning">Two-factor will be turned off for this account</StatusLine>
            <div className="flex shrink-0 items-center gap-2">
              <CardDialogButton onClick={onDone} disabled={isTurnOffPending}>
                Cancel
              </CardDialogButton>
              <CardDialogButton
                type="submit"
                form={formId}
                variant="danger"
                disabled={isTurnOffPending}
                isBusy={isTurnOffPending}
              >
                {isTurnOffPending ? "Turning off" : "Turn off two-factor"}
              </CardDialogButton>
            </div>
          </>,
          footerSlot,
        )}
    </>
  );
};
