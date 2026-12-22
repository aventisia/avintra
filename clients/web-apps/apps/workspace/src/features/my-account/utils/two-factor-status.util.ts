import type { TwoFactorStatusDto } from "../dtos/two-factor-status.dto";

type TwoFactorStatusCopy = {
  label: string;
  description: string;
  footer: string;
};

const getTwoFactorStatusCopy = (status: TwoFactorStatusDto): TwoFactorStatusCopy => {
  if (status.workspaceRequiresTwoFactor) {
    return {
      label: "Required by workspace",
      description: status.authenticatorEnrolled
        ? "Your workspace requires two-factor authentication. You'll enter a code from your authenticator app when you sign in."
        : "Your workspace requires two-factor authentication. You'll receive a code by email until you set up an authenticator app.",
      footer: "Required by your workspace",
    };
  }

  if (status.authenticatorEnrolled) {
    return {
      label: "Authenticator app",
      description: "You'll enter a 6-digit code from your authenticator app when you sign in.",
      footer: "Two-factor is on",
    };
  }

  if (status.twoFactorEnabled) {
    return {
      label: "Email codes",
      description: "We'll email you a 6-digit code when you sign in.",
      footer: "Two-factor is on",
    };
  }

  return {
    label: "Off",
    description: "Set up an authenticator app to add a second step at sign-in.",
    footer: "Two-factor is off",
  };
};

export { getTwoFactorStatusCopy };
