/** Code confirming a request to turn off two-factor authentication. */
interface TurnOffTwoFactorDto {
  /** Current authenticator code or emailed code */
  secretCode: string;

  /** Emailed code record id, when no authenticator is enrolled */
  verificationCodeId: string | null;
}

export { type TurnOffTwoFactorDto };
