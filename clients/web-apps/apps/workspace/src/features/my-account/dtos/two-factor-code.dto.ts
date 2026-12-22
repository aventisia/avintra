/** Six-digit authenticator code for changing or confirming enrollment. */
interface TwoFactorCodeDto {
  /** Six-digit code from the authenticator app */
  secretCode: string;
}

export { type TwoFactorCodeDto };
