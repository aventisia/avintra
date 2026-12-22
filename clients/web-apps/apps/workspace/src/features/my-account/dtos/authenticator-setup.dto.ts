/** Setup material of a pending authenticator app enrollment. */
interface AuthenticatorSetupDto {
  /** Base32 setup key for manual entry */
  secretKey: string;

  /** Otpauth URI encoded in the setup QR code */
  otpauthUri: string;

  /** Account label shown in the authenticator app */
  accountLabel: string;
}

export { type AuthenticatorSetupDto };
