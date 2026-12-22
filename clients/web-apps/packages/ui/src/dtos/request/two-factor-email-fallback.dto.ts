/** Request to send a fresh email code for an open two-factor challenge. */
interface TwoFactorEmailFallbackDto {
  /** Challenge token of the attempt */
  challengeId: string;
}

export { type TwoFactorEmailFallbackDto };
