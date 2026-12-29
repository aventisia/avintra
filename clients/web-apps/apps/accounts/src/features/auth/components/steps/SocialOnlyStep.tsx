import { SeparatorWithText } from "@avplatform/ui";
import { Button } from "@avplatform/ui/buttons";

import { useSendCodeMutation } from "../../hooks/useSendCodeMutation.hook";
import { useSocialSignInMutation } from "../../hooks/useSocialSignInMutation.hook";
import { useAuthStore } from "../../stores/auth-store";
import { isSocialProvider } from "../../utils/social-provider.util";
import { AuthStepLayout } from "../AuthStepLayout";
import { IdentityChip } from "../IdentityChip";
import { PROVIDER_LOGOS, SocialButtons } from "../SocialButtons";

/**
 * An account without a password that signs in with a provider: offers the provider button and
 * the emailed-code path to set a first password.
 */
const SocialOnlyStep = () => {
  const email = useAuthStore((state) => state.email);
  const provider = useAuthStore((state) => state.socialLoginProvider) ?? "";
  const { socialSignInMutation, pendingProvider } = useSocialSignInMutation();
  const { sendCodeMutation, isSendCodePending } = useSendCodeMutation();

  const ProviderLogo = isSocialProvider(provider) ? PROVIDER_LOGOS[provider] : null;

  return (
    <AuthStepLayout
      title={`Continue with ${provider}`}
      description={`This account has no password yet. Continue with ${provider}, or set one with a code sent to your email.`}
      identity={
        <IdentityChip
          email={email}
          leading={ProviderLogo && <ProviderLogo className="size-3.5 text-ink" />}
        />
      }
    >
      <div className="flex flex-col gap-5">
        {isSocialProvider(provider) ? (
          <SocialButtons
            providers={[provider]}
            onProviderClick={socialSignInMutation}
            pendingProvider={pendingProvider}
          />
        ) : (
          <Button
            className="w-full"
            variant="outline"
            size="lg"
            disabled={Boolean(pendingProvider)}
            onClick={() => socialSignInMutation(provider)}
          >
            Continue with {provider}
          </Button>
        )}
        <SeparatorWithText overlayText="or" />
        <Button
          className="w-full"
          variant="ghost"
          size="lg"
          disabled={isSendCodePending}
          onClick={() => sendCodeMutation({ email, purpose: "reset-pwd" })}
        >
          {isSendCodePending ? "Sending code…" : "Set a password"}
        </Button>
      </div>
    </AuthStepLayout>
  );
};

export { SocialOnlyStep };
