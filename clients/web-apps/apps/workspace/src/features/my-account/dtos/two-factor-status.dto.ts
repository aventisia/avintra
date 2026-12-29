/** Two-factor authentication state of the signed-in user's account. */
interface TwoFactorStatusDto {
  /** Whether two-factor authentication is on for the account */
  twoFactorEnabled: boolean;

  /** Whether the workspace requires two-factor authentication */
  workspaceRequiresTwoFactor: boolean;

  /** Whether an authenticator app is enrolled */
  authenticatorEnrolled: boolean;
}

export { type TwoFactorStatusDto };
