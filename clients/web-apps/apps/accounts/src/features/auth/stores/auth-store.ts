import { create } from "zustand";

import type { TwoFactorMethod } from "../utils/two-factor.util";

type AuthIntent = "sign-in" | "sign-up" | "reset";

type AuthStep =
  "start" | "password" | "create" | "code" | "new-password" | "social-only" | "set-password";

type EmailCodeChallenge = {
  purpose: "verify-email" | "reset-pwd";
  email: string;
  codeId: string;
  requestType: string;
};

type SocialLinkCodeChallenge = {
  purpose: "social-link";
  email: string;
  codeId: string;
  provider: string;
  redirectUrl: string | null;
  hasPlanIntent: boolean;
  currency: string | null;
  frequency: string | null;
};

type TwoFactorCodeChallenge = {
  purpose: "two-fa";
  email: string;
  method: TwoFactorMethod;
  challengeId: string;
  codeId: string | null;
};

type SocialTwoFactorCodeChallenge = {
  purpose: "social-two-fa";
  email: string;
  method: TwoFactorMethod;
  challengeId: string;
  codeId: string | null;
  provider: string;
  redirectUrl: string | null;
  hasPlanIntent: boolean;
  currency: string | null;
  frequency: string | null;
};

type CodeChallenge =
  | EmailCodeChallenge
  | SocialLinkCodeChallenge
  | TwoFactorCodeChallenge
  | SocialTwoFactorCodeChallenge;

type CodePurpose = CodeChallenge["purpose"];

type State = {
  step: AuthStep;

  /** The email the flow is running for; kept on "change email" so the start step can prefill it */
  email: string;

  /** Held in memory only, to create the account after its email is verified */
  pwd: string;

  /** Whether the email belongs to an account with no password, so "back to sign in" has nowhere to go */
  isPasswordless: boolean;

  /** The provider a passwordless account is linked to */
  socialLoginProvider: string | null;

  codeChallenge: CodeChallenge | null;
};

type Actions = {
  showStep: (step: AuthStep) => void;
  continueAs: (email: string, step: AuthStep, socialLoginProvider?: string | null) => void;
  setPwd: (pwd: string) => void;
  startCodeChallenge: (codeChallenge: CodeChallenge) => void;
  changeEmail: () => void;
  reset: () => void;
};

const initialState: State = {
  step: "start",
  email: "",
  pwd: "",
  isPasswordless: false,
  socialLoginProvider: null,
  codeChallenge: null,
};

/**
 * One store for sign-in, sign-up and password reset. It outlives route changes on purpose: the
 * social callback screen hands its code challenge to `/login` through it.
 */
const useAuthStore = create<State & Actions>((set) => ({
  ...initialState,

  showStep: (step) => set({ step }),
  continueAs: (email, step, socialLoginProvider = null) =>
    set({
      email,
      step,
      socialLoginProvider,
      isPasswordless: step === "set-password" || step === "social-only",
      codeChallenge: null,
    }),
  setPwd: (pwd) => set({ pwd }),
  startCodeChallenge: (codeChallenge) =>
    set({ codeChallenge, email: codeChallenge.email, step: "code" }),
  changeEmail: () => set((state) => ({ ...initialState, email: state.email })),
  reset: () => set(initialState),
}));

export {
  type AuthIntent,
  type AuthStep,
  type CodeChallenge,
  type CodePurpose,
  type EmailCodeChallenge,
  type SocialLinkCodeChallenge,
  type SocialTwoFactorCodeChallenge,
  type TwoFactorCodeChallenge,
  useAuthStore,
};
