/** Emailed confirmation code required to start authenticator setup. */
interface TwoFactorSetupDto {
  /** Primary key of the verification code database record */
  verificationCodeId: string;

  /** Six-digit emailed confirmation code */
  secretCode: string;
}

export { type TwoFactorSetupDto };
