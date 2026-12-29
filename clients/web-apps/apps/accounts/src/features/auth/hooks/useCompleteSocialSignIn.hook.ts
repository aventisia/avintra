import type { SocialCallbackDto } from "@avplatform/ui/dtos";
import { toast } from "@avplatform/ui/sonner";
import { markFreshLogin, setUserSessionLocally } from "@avplatform/ui/utils";
import { useNavigate } from "react-router-dom";

import {
  buildOnboardingUrl,
  rememberSsoOnboardingIntent,
} from "@/constants/post-login-destination.constant";
import { ADD_TENANT, NO_ACTIVE_SUBSCRIPTION, SOCIAL_SIGN_IN_STATUS } from "@/constants/variables";

import { useAuthStore } from "../stores/auth-store";
import { rememberSignInMethod } from "../utils/last-sign-in-method.util";
import { getSocialSignInDestination } from "../utils/sign-in-destination.util";
import { toTwoFactorMethod } from "../utils/two-factor.util";

/**
 * Moves a resolved social sign-in to its next screen: a session redirect, the two-step or
 * account-link code on `/login`, or the tenant's single sign-on.
 */
const useCompleteSocialSignIn = () => {
  const navigate = useNavigate();
  const startCodeChallenge = useAuthStore((state) => state.startCodeChallenge);
  const reset = useAuthStore((state) => state.reset);

  const completeSocialSignIn = (data: SocialCallbackDto, message: string) => {
    if (data.status === SOCIAL_SIGN_IN_STATUS.SsoRequired && data.ssoLoginUrl) {
      rememberSsoOnboardingIntent(data.ssoLoginUrl, data);
      window.location.assign(data.ssoLoginUrl);
      return;
    }

    if (data.status === SOCIAL_SIGN_IN_STATUS.TwoFARequired) {
      if (!data.challengeId) {
        toast.error("Something went wrong. Please try again.");
        return;
      }

      startCodeChallenge({
        purpose: "social-two-fa",
        email: data.email ?? "",
        method: toTwoFactorMethod(data.method),
        challengeId: data.challengeId,
        codeId: data.verificationCodeId,
        provider: data.provider ?? "",
        redirectUrl: data.redirectUrl,
        hasPlanIntent: data.hasPlanIntent,
        currency: data.currency,
        frequency: data.frequency,
      });
      navigate("/login");
      return;
    }

    if (data.status === SOCIAL_SIGN_IN_STATUS.LinkCodeRequired && data.verificationCodeId) {
      startCodeChallenge({
        purpose: "social-link",
        email: data.email ?? "",
        codeId: data.verificationCodeId,
        provider: data.provider ?? "",
        redirectUrl: data.redirectUrl,
        hasPlanIntent: data.hasPlanIntent,
        currency: data.currency,
        frequency: data.frequency,
      });
      navigate("/login");
      return;
    }

    if (data.status === SOCIAL_SIGN_IN_STATUS.SignedIn && data.userSession) {
      if (data.provider) rememberSignInMethod(data.provider);

      if (message.includes(ADD_TENANT) || message.includes(NO_ACTIVE_SUBSCRIPTION)) {
        window.location.assign(buildOnboardingUrl(data));
        return;
      }

      markFreshLogin();
      const userSession = setUserSessionLocally(data.userSession);
      reset();
      window.location.assign(getSocialSignInDestination(data, userSession.email));
      return;
    }

    toast.error("Something went wrong. Please try again.");
  };

  return { completeSocialSignIn };
};

export { useCompleteSocialSignIn };
