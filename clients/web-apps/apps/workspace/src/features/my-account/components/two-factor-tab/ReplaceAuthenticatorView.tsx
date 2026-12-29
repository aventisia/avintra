import { useId } from "react";
import { createPortal } from "react-dom";

import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { StatusLine } from "@/components/card-dialog/StatusLine";

import type { AuthenticatorSetupDto } from "../../dtos/authenticator-setup.dto";
import { useTwoFactorCodeForm } from "../../hooks/useTwoFactorCodeForm.hook";
import { useStartTwoFactorReplacement } from "../../hooks/useTwoFactorMutations.hook";
import type { AccountTabProps } from "../../types/account-tab.type";
import { TwoFactorCodeForm } from "./TwoFactorCodeForm";

type ReplaceAuthenticatorViewProps = AccountTabProps & {
  onCancel: () => void;
  onStarted: (setup: AuthenticatorSetupDto) => void;
};

export const ReplaceAuthenticatorView = ({
  footerSlot,
  onCancel,
  onStarted,
}: ReplaceAuthenticatorViewProps) => {
  const form = useTwoFactorCodeForm();
  const formId = useId();
  const { startReplacement, isReplacePending, replaceError, resetReplaceError } =
    useStartTwoFactorReplacement();

  const handleSubmit = (code: string) => {
    resetReplaceError();
    startReplacement(
      { secretCode: code },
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
          <p className="text-[13px] font-semibold text-ink">Change authenticator</p>
          <p className="mt-1 text-[12px] text-muted-foreground">
            Enter the 6-digit code from your current authenticator app, then scan a new setup code.
            Your current authenticator keeps working until you confirm the new one.
          </p>
        </div>

        <div>
          <p className="mb-2 text-[12.5px] font-semibold text-ink-2">Current authenticator code</p>
          <TwoFactorCodeForm
            form={form}
            formId={formId}
            onSubmit={handleSubmit}
            errorMessage={replaceError}
            disabled={isReplacePending}
          />
        </div>
      </div>

      {footerSlot &&
        createPortal(
          <>
            <StatusLine tone="idle">Your current authenticator stays active</StatusLine>
            <div className="flex shrink-0 items-center gap-2">
              <CardDialogButton onClick={onCancel} disabled={isReplacePending}>
                Cancel
              </CardDialogButton>
              <CardDialogButton
                type="submit"
                form={formId}
                variant="primary"
                disabled={isReplacePending}
                isBusy={isReplacePending}
              >
                {isReplacePending ? "Checking" : "Continue"}
              </CardDialogButton>
            </div>
          </>,
          footerSlot,
        )}
    </>
  );
};
