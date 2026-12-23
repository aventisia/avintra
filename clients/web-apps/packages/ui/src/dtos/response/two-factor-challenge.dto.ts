import type { TwoFactorMethodEnum } from "../../enums";

/** Next step of a two-factor sign-in challenge. */
interface TwoFactorChallengeDto {
  /** How the code is delivered */
  method: TwoFactorMethodEnum;

  /** Account email the sign-in belongs to */
  email: string;

  /** Token binding the challenge to the successful sign-in step */
  challengeId: string;

  /** Emailed code record id, when the challenge uses an email code */
  verificationCodeId: string | null;

  /** The purpose for which code was generated */
  requestType: string;
}

export { type TwoFactorChallengeDto };
