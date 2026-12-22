import type {
  CheckVerificationCodeDto,
  IHttpResponse,
  TwoFactorChallengeDto,
  TwoFactorEmailFallbackDto,
  UserSessionDto,
  VerifyAuthenticatorCodeDto,
} from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import type { CreateAccountDto } from "../dtos/create-account.dto";
import type { PwdLoginDto } from "../dtos/pwd-login.dto";
import type { PwdResetDto } from "../dtos/pwd-reset.dto";

const baseAPIURL: string = `${import.meta.env.VITE_ACCOUNTS_API_PATH}/auth`;

/** Authenticates an individual or tenant user with email and password */
const authenticateUser = (postObj: PwdLoginDto) => {
  return axiosInstance
    .post<IHttpResponse<UserSessionDto | TwoFactorChallengeDto>>(`${baseAPIURL}/login`, postObj)
    .then((res) => res.data);
};

/** Checks the TwoFA verification code for the provided username */
const checkTwoFAVerificationCode = (postObj: CheckVerificationCodeDto) => {
  return axiosInstance
    .post<IHttpResponse<UserSessionDto>>(`${baseAPIURL}/verify-2fa-code`, postObj)
    .then((res) => res.data);
};

/** Checks the six-digit code from the enrolled authenticator app for an open sign-in challenge */
const verifyAuthenticatorCode = (postObj: VerifyAuthenticatorCodeDto) => {
  return axiosInstance
    .post<IHttpResponse<UserSessionDto>>(`${baseAPIURL}/verify-authenticator-code`, postObj)
    .then((res) => res.data);
};

/** Switches an open two-factor challenge to email and sends a fresh six-digit email code */
const sendTwoFactorEmailFallback = (postObj: TwoFactorEmailFallbackDto) => {
  return axiosInstance
    .post<IHttpResponse<TwoFactorChallengeDto>>(`${baseAPIURL}/two-factor/email-fallback`, postObj)
    .then((res) => res.data);
};

/** Creates an individual user (IU) account once its email is verified */
const createAccount = (postObj: CreateAccountDto) => {
  return axiosInstance
    .post<IHttpResponse<UserSessionDto>>(`${baseAPIURL}/create-user-account`, postObj)
    .then((res) => res.data);
};

/** Sets a new password after a verified reset code */
const resetPwd = (postObj: PwdResetDto) => {
  return axiosInstance
    .post<IHttpResponse<boolean>>(`${baseAPIURL}/reset-pwd`, postObj)
    .then((res) => res.data);
};

export {
  authenticateUser,
  checkTwoFAVerificationCode,
  createAccount,
  resetPwd,
  sendTwoFactorEmailFallback,
  verifyAuthenticatorCode,
};
