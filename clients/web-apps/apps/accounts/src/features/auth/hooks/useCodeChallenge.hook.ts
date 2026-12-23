import { checkVerificationCode } from "@avplatform/ui/apis/accounts-auth-apis";
import { USER_NAME_LS_KEY } from "@avplatform/ui/constants";
import type { IHttpResponse, TwoFactorChallengeDto, UserSessionDto } from "@avplatform/ui/dtos";
import { VerificationCodeRequestTypesEnum } from "@avplatform/ui/enums";
import { useCarryParams } from "@avplatform/ui/hooks";
import { toast } from "@avplatform/ui/sonner";
import { markFreshLogin, setUserSessionLocally } from "@avplatform/ui/utils";
import { useMutation } from "@tanstack/react-query";
import type { UseFormReturn } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import type * as z from "zod";

import { getDesktopConfirmationPath } from "@/constants/desktop-intent.util";
import {
  buildOnboardingUrl,
  hasPlanIntent,
  resolvePostLoginDestination,
} from "@/constants/post-login-destination";
import { ADD_TENANT, NO_ACTIVE_SUBSCRIPTION } from "@/constants/variables";

import {
  checkTwoFAVerificationCode,
  createAccount,
  sendTwoFactorEmailFallback,
  verifyAuthenticatorCode,
} from "../apis/auth.apis";
import { resendSocialChallenge, verifySocialLink } from "../apis/social-sign-in.apis";
import type { codeFormSchema } from "../constants/auth-zod-schemas";
import { useAuthStore } from "../stores/auth-store";
import { rememberSignInMethod } from "../utils/last-sign-in-method.util";
import {
  buildRedirectPath,
  getPostLoginPath,
  getSocialSignInDestination,
} from "../utils/sign-in-destination.util";
import { useCompleteSocialSignIn } from "./useCompleteSocialSignIn.hook";
import { useSendCodeMutation } from "./useSendCodeMutation.hook";

type CodeFormValues = z.infer<typeof codeFormSchema>;
type TwoFactorSignInResult = IHttpResponse<UserSessionDto>;

const announceNewCode = () => {
  toast.success("We sent a new code to your email.", { className: "sonner-toaster-sm" });
};

/**
 * Submits and resends the code step for whichever challenge is open: sign-up email
 * verification, password reset, two-step verification, or a Google/GitHub account link.
 * A rejected code stays on the step with the reason under the code boxes.
 */
const useCodeChallenge = (form: UseFormReturn<CodeFormValues>) => {
  const navigate = useNavigate();
  const withQueryParams = useCarryParams(["plan", "currency", "frequency"]);
  const showStep = useAuthStore((state) => state.showStep);
  const startCodeChallenge = useAuthStore((state) => state.startCodeChallenge);
  const reset = useAuthStore((state) => state.reset);

  const { completeSocialSignIn } = useCompleteSocialSignIn();
  const { sendCodeMutation, isSendCodePending } = useSendCodeMutation();

  const rejectCode = (error: unknown) => {
    form.reset({ code: "" });
    if (typeof error === "string") form.setError("code", { message: error }, { shouldFocus: true });
  };

  const completeTwoFactorSignIn = ({ data, message }: TwoFactorSignInResult) => {
    const { codeChallenge } = useAuthStore.getState();

    if (codeChallenge?.purpose === "social-two-fa") {
      rememberSignInMethod(codeChallenge.provider);

      if (message.includes(ADD_TENANT) || message.includes(NO_ACTIVE_SUBSCRIPTION)) {
        window.location.assign(buildOnboardingUrl(codeChallenge.hasPlanIntent));
        return;
      }

      markFreshLogin();
      const userSession = setUserSessionLocally(data);
      window.location.assign(getSocialSignInDestination(codeChallenge, userSession.email));
      return;
    }

    markFreshLogin();
    const userSession = setUserSessionLocally(data);

    rememberSignInMethod("email");
    reset();
    navigate(getPostLoginPath(userSession.email));
  };

  const createAccountMutation = useMutation({
    mutationFn: createAccount,
    onSuccess: ({ data, message }, { email }) => {
      localStorage.setItem(USER_NAME_LS_KEY, email);
      rememberSignInMethod("email");
      reset();
      markFreshLogin();
      const userSession = setUserSessionLocally(data);

      if (message.includes(ADD_TENANT) || hasPlanIntent()) {
        navigate(withQueryParams("/onboarding"));
        return;
      }

      navigate(
        getDesktopConfirmationPath() ??
          buildRedirectPath(
            userSession.deploymentType == "Enterprise"
              ? import.meta.env.VITE_WORKSPACE_PATH
              : resolvePostLoginDestination(userSession.email),
          ),
      );
    },
    onError: rejectCode,
  });

  const verifyResetCodeMutation = useMutation({
    mutationFn: checkVerificationCode,
    onSuccess: () => showStep("new-password"),
    onError: rejectCode,
  });

  const checkTwoFACodeMutation = useMutation({
    mutationFn: checkTwoFAVerificationCode,
    onSuccess: completeTwoFactorSignIn,
    onError: rejectCode,
  });

  const verifyAuthenticatorCodeMutation = useMutation({
    mutationFn: verifyAuthenticatorCode,
    onSuccess: completeTwoFactorSignIn,
    onError: rejectCode,
  });

  const verifySocialLinkMutation = useMutation({
    mutationFn: verifySocialLink,
    onSuccess: ({ data, message }) => completeSocialSignIn(data, message),
    onError: rejectCode,
  });

  const resendSocialChallengeMutation = useMutation({
    mutationFn: resendSocialChallenge,
    onSuccess: ({ data }) => {
      if (!data?.verificationCodeId) {
        toast.error("Something went wrong. Please try again.");
        return;
      }

      const { codeChallenge } = useAuthStore.getState();
      if (codeChallenge?.purpose !== "social-link") return;

      startCodeChallenge({ ...codeChallenge, codeId: data.verificationCodeId });
      announceNewCode();
    },
    onError: (error) => {
      toast.error(String(error));
    },
  });

  const applyEmailFallback = (data: TwoFactorChallengeDto, onDone?: () => void) => {
    if (!data.verificationCodeId) {
      toast.error("Something went wrong. Please try again.");
      return;
    }

    const { codeChallenge } = useAuthStore.getState();
    if (codeChallenge?.purpose === "two-fa") {
      startCodeChallenge({
        ...codeChallenge,
        method: "email",
        challengeId: data.challengeId,
        codeId: data.verificationCodeId,
      });
    } else if (codeChallenge?.purpose === "social-two-fa") {
      startCodeChallenge({
        ...codeChallenge,
        method: "email",
        challengeId: data.challengeId,
        codeId: data.verificationCodeId,
      });
    } else {
      return;
    }

    onDone?.();
  };

  const sendEmailFallbackMutation = useMutation({
    mutationFn: sendTwoFactorEmailFallback,
    onError: (error) => {
      toast.error(String(error));
    },
  });

  const resendTwoFactorEmailCode = () => {
    const { codeChallenge } = useAuthStore.getState();
    if (
      !codeChallenge ||
      (codeChallenge.purpose !== "two-fa" && codeChallenge.purpose !== "social-two-fa")
    )
      return;

    form.reset({ code: "" });
    sendEmailFallbackMutation.mutate(
      { challengeId: codeChallenge.challengeId },
      { onSuccess: (response) => applyEmailFallback(response.data, announceNewCode) },
    );
  };

  const submitCode = ({ code }: CodeFormValues) => {
    const { codeChallenge, pwd } = useAuthStore.getState();
    if (!codeChallenge) return;

    switch (codeChallenge.purpose) {
      case "verify-email":
        createAccountMutation.mutate({
          email: codeChallenge.email,
          pwd,
          verificationCodeId: codeChallenge.codeId,
          secretCode: code,
          isSocialSignUp: false,
        });
        return;
      case "reset-pwd":
        verifyResetCodeMutation.mutate({
          email: codeChallenge.email,
          verificationCodeId: codeChallenge.codeId,
          requestType: codeChallenge.requestType,
          secretCode: code,
        });
        return;
      case "two-fa":
      case "social-two-fa":
        if (codeChallenge.method === "authenticator") {
          verifyAuthenticatorCodeMutation.mutate({
            challengeId: codeChallenge.challengeId,
            secretCode: code,
          });
          return;
        }
        if (!codeChallenge.codeId) {
          toast.error("Something went wrong. Please try again.");
          return;
        }
        checkTwoFACodeMutation.mutate({
          email: codeChallenge.email,
          verificationCodeId: codeChallenge.codeId,
          requestType: VerificationCodeRequestTypesEnum.TwoFA,
          secretCode: code,
        });
        return;
      case "social-link":
        verifySocialLinkMutation.mutate({
          verificationCodeId: codeChallenge.codeId,
          secretCode: code,
        });
    }
  };

  const resendCode = () => {
    const { codeChallenge } = useAuthStore.getState();
    if (!codeChallenge) return;

    form.reset({ code: "" });

    switch (codeChallenge.purpose) {
      case "verify-email":
      case "reset-pwd":
        sendCodeMutation(
          { email: codeChallenge.email, purpose: codeChallenge.purpose },
          { onSuccess: announceNewCode },
        );
        return;
      case "two-fa":
      case "social-two-fa":
        resendTwoFactorEmailCode();
        return;
      case "social-link":
        resendSocialChallengeMutation.mutate({
          verificationCodeId: codeChallenge.codeId,
          email: codeChallenge.email,
          provider: codeChallenge.provider,
        });
    }
  };

  const switchToEmailCode = () => {
    const { codeChallenge } = useAuthStore.getState();
    if (
      !codeChallenge ||
      (codeChallenge.purpose !== "two-fa" && codeChallenge.purpose !== "social-two-fa")
    )
      return;

    form.reset({ code: "" });
    sendEmailFallbackMutation.mutate(
      { challengeId: codeChallenge.challengeId },
      { onSuccess: (response) => applyEmailFallback(response.data) },
    );
  };

  const isSubmitPending =
    createAccountMutation.isPending ||
    verifyResetCodeMutation.isPending ||
    checkTwoFACodeMutation.isPending ||
    verifyAuthenticatorCodeMutation.isPending ||
    verifySocialLinkMutation.isPending ||
    sendEmailFallbackMutation.isPending;

  const isResendPending =
    isSendCodePending ||
    resendSocialChallengeMutation.isPending ||
    sendEmailFallbackMutation.isPending;

  return {
    submitCode,
    resendCode,
    switchToEmailCode,
    isSubmitPending,
    isResendPending,
    isEmailFallbackPending: sendEmailFallbackMutation.isPending,
  };
};

export { useCodeChallenge };
