/** Request to confirm an authenticator app sign-in challenge. */
interface VerifyAuthenticatorCodeDto {
  /** Challenge token returned by the sign-in step */
  challengeId: string;

  /** Six-digit code from the authenticator app */
  secretCode: string;
}

export { type VerifyAuthenticatorCodeDto };
