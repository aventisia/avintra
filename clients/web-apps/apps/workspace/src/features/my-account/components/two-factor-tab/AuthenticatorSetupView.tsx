import { QRCodeSVG } from "qrcode.react";
import { useId } from "react";
import { createPortal } from "react-dom";

import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { StatusLine } from "@/components/card-dialog/StatusLine";

import type { AuthenticatorSetupDto } from "../../dtos/authenticator-setup.dto";
import { useTwoFactorCodeForm } from "../../hooks/useTwoFactorCodeForm.hook";
import { useConfirmTwoFactorSetup } from "../../hooks/useTwoFactorMutations.hook";
import type { AccountTabProps } from "../../types/account-tab.type";
import { AccountInfoRow } from "../account-dialog/AccountInfoRow";
import { TwoFactorCodeForm } from "./TwoFactorCodeForm";

type AuthenticatorSetupViewProps = AccountTabProps & {
  setup: AuthenticatorSetupDto;
  isReplacement: boolean;
  onDone: () => void;
};

export const AuthenticatorSetupView = ({
  setup,
  isReplacement,
  footerSlot,
  onDone,
}: AuthenticatorSetupViewProps) => {
  const form = useTwoFactorCodeForm();
  const formId = useId();
  const { confirmSetup, isConfirmPending, confirmError, resetConfirmError } =
    useConfirmTwoFactorSetup();

  const handleSubmit = (code: string) => {
    resetConfirmError();
    confirmSetup({ secretCode: code }, { onSuccess: () => onDone() });
  };

  return (
    <>
      <div className="space-y-4">
        <div>
          <p className="text-[13px] font-semibold text-ink">
            {isReplacement ? "Change authenticator" : "Set up authenticator"}
          </p>
          <p className="mt-1 text-[12px] text-muted-foreground">
            {isReplacement
              ? "Scan this QR code with your new authenticator app, or enter the setup key manually. Your current authenticator keeps working until you confirm the new one."
              : "Scan this QR code with your authenticator app, or enter the setup key manually, then enter the 6-digit code it shows."}
          </p>
        </div>

        <div className="flex justify-center rounded-md bg-white p-3 ring-1 ring-line">
          <QRCodeSVG
            value={setup.otpauthUri}
            size={168}
            level="M"
            title="Authenticator setup QR code"
          />
        </div>

        <AccountInfoRow label="Account" value={setup.accountLabel} />

        <div className="rounded-md bg-sunken/80 px-3.5 py-2.5 ring-1 ring-line">
          <p className="text-[12px] text-muted-foreground">Setup key</p>
          <p className="font-mono text-[13px] font-semibold tracking-wide break-all text-ink">
            {setup.secretKey}
          </p>
        </div>

        <div>
          <p className="mb-2 text-[12.5px] font-semibold text-ink-2">6-digit code</p>
          <TwoFactorCodeForm
            form={form}
            formId={formId}
            onSubmit={handleSubmit}
            errorMessage={confirmError}
            disabled={isConfirmPending}
          />
        </div>
      </div>

      {footerSlot &&
        createPortal(
          <>
            <StatusLine tone="idle">
              {isReplacement ? "Old authenticator still active" : "Not enrolled until you confirm"}
            </StatusLine>
            <div className="flex shrink-0 items-center gap-2">
              <CardDialogButton onClick={onDone} disabled={isConfirmPending}>
                Cancel
              </CardDialogButton>
              <CardDialogButton
                type="submit"
                form={formId}
                variant="primary"
                disabled={isConfirmPending}
                isBusy={isConfirmPending}
              >
                {isConfirmPending
                  ? "Confirming"
                  : isReplacement
                    ? "Confirm new authenticator"
                    : "Turn on two-factor"}
              </CardDialogButton>
            </div>
          </>,
          footerSlot,
        )}
    </>
  );
};
