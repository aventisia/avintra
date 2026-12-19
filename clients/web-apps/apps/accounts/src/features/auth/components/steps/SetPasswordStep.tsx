import { Button } from "@avplatform/ui/buttons";

import { useSendCodeMutation } from "../../hooks/useSendCodeMutation.hook";
import { useAuthStore } from "../../stores/auth-store";
import { AuthStepLayout } from "../AuthStepLayout";
import { IdentityChip } from "../IdentityChip";

/** An account that was set up without a password: "Send code" starts the reset that sets its first one. */
const SetPasswordStep = () => {
  const email = useAuthStore((state) => state.email);
  const { sendCodeMutation, isSendCodePending } = useSendCodeMutation();

  return (
    <AuthStepLayout
      title="Set your password"
      description="This account doesn't have a password yet. We'll email you a 6-digit code to set one."
      identity={<IdentityChip email={email} />}
    >
      <Button
        className="w-full"
        size="lg"
        disabled={isSendCodePending}
        onClick={() => sendCodeMutation({ email, purpose: "reset-pwd" })}
      >
        {isSendCodePending ? "Sending…" : "Send code"}
      </Button>
    </AuthStepLayout>
  );
};

export { SetPasswordStep };
