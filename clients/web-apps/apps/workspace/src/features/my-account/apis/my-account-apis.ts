import { IHttpResponse } from "@avplatform/ui/dtos";
import type { CreatedVerificationCodeDto } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";

import type { ActiveSessionDto } from "../dtos/active-session-dto";
import type { AuthenticatorSetupDto } from "../dtos/authenticator-setup.dto";
import type { DeactivateUserAccountDto } from "../dtos/deactivate-user-account-dto";
import type { DeactivationStatusDto } from "../dtos/deactivation-status-user-account-dto";
import type { EmailUpdateDto } from "../dtos/email-update-dto";
import type { UserBillingAddressDto } from "../dtos/my-account-company-dto";
import type { MyAccountPasswordDto } from "../dtos/my-account-password-dto";
import type { MyAccountDto } from "../dtos/my-account-profile-dto";
import type { TurnOffTwoFactorDto } from "../dtos/turn-off-two-factor.dto";
import type { TwoFactorCodeDto } from "../dtos/two-factor-code.dto";
import type { TwoFactorSetupDto } from "../dtos/two-factor-setup.dto";
import type { TwoFactorStatusDto } from "../dtos/two-factor-status.dto";

const baseAPIURL: string = `${import.meta.env.VITE_ACCOUNTS_API_PATH}/me`;

export const getMyProfileInfo = () =>
  axiosInstance.get<IHttpResponse<MyAccountDto>>(`${baseAPIURL}/profile`).then((res) => res.data);

export const isAccountDeactivated = () =>
  axiosInstance
    .get<IHttpResponse<boolean>>(`${baseAPIURL}/is-account-deactivated`)
    .then((res) => res.data);

export const updateMyProfileInfo = (myAccountDto: Omit<MyAccountDto, "hasPassword">) =>
  axiosInstance
    .put<IHttpResponse<MyAccountDto>>(`${baseAPIURL}/update-profile`, myAccountDto)
    .then((res) => res.data);

export const updateBillingAddress = (companyDto: UserBillingAddressDto) =>
  axiosInstance
    .put<IHttpResponse<UserBillingAddressDto>>(`${baseAPIURL}/update-billing-address`, companyDto)
    .then((res) => res.data);

export const getBillingAddress = () =>
  axiosInstance
    .get<IHttpResponse<UserBillingAddressDto>>(`${baseAPIURL}/billing-address`)
    .then((res) => res.data);

export const updateMyAccountPassword = (myAccountPasswordDto: MyAccountPasswordDto) =>
  axiosInstance
    .post<IHttpResponse<boolean>>(`${baseAPIURL}/update-pwd`, myAccountPasswordDto)
    .then((res) => res.data);

export const updateMyAccountEmail = (emailUpdateDto: EmailUpdateDto) =>
  axiosInstance
    .post<IHttpResponse<EmailUpdateDto>>(`${baseAPIURL}/update-email`, emailUpdateDto)
    .then((res) => res.data);

/** Gets the two-factor authentication status of the signed-in user's account. */
export const getTwoFactorStatus = () =>
  axiosInstance
    .get<IHttpResponse<TwoFactorStatusDto>>(`${baseAPIURL}/2fa-status`)
    .then((res) => res.data);

/** Sends the emailed confirmation code required to start an authenticator app setup for the signed-in user. */
export const sendTwoFactorSetupEmailCode = () =>
  axiosInstance
    .post<IHttpResponse<CreatedVerificationCodeDto>>(`${baseAPIURL}/two-factor/setup/email-code`)
    .then((res) => res.data);

/** Verifies the emailed confirmation code and starts an authenticator app setup for the signed-in user. */
export const startTwoFactorSetup = (twoFactorSetupDto: TwoFactorSetupDto) =>
  axiosInstance
    .post<IHttpResponse<AuthenticatorSetupDto>>(`${baseAPIURL}/two-factor/setup`, twoFactorSetupDto)
    .then((res) => res.data);

/** Verifies the current authenticator code and starts a replacement setup for the signed-in user. */
export const startTwoFactorReplacement = (twoFactorCodeDto: TwoFactorCodeDto) =>
  axiosInstance
    .post<IHttpResponse<AuthenticatorSetupDto>>(
      `${baseAPIURL}/two-factor/replace`,
      twoFactorCodeDto,
    )
    .then((res) => res.data);

/** Confirms the pending authenticator setup or replacement for the signed-in user. */
export const confirmTwoFactorSetup = (twoFactorCodeDto: TwoFactorCodeDto) =>
  axiosInstance
    .post<IHttpResponse<boolean>>(`${baseAPIURL}/two-factor/confirm`, twoFactorCodeDto)
    .then((res) => res.data);

/** Sends an emailed code for turning off two-factor authentication when no authenticator is enrolled. */
export const sendTwoFactorEmailCode = () =>
  axiosInstance
    .post<IHttpResponse<CreatedVerificationCodeDto>>(`${baseAPIURL}/two-factor/email-code`)
    .then((res) => res.data);

/** Turns off the signed-in user's two-factor authentication after verifying the supplied code. */
export const turnOffTwoFactor = (turnOffTwoFactorDto: TurnOffTwoFactorDto) =>
  axiosInstance
    .post<IHttpResponse<boolean>>(`${baseAPIURL}/two-factor/turn-off`, turnOffTwoFactorDto)
    .then((res) => res.data);

export const getActiveSessions = () =>
  axiosInstance
    .get<IHttpResponse<ActiveSessionDto[]>>(`${baseAPIURL}/active-sessions`)
    .then((res) => res.data);

export const postTerminateSessions = (postObj: string[]) =>
  axiosInstance
    .post<IHttpResponse<string[]>>(`${baseAPIURL}/terminate-sessions`, {
      howSessionEnded: "SessionHasExpired",
      sessionIdList: postObj,
    })
    .then((res) => res.data);

export const deactivateMyAccount = (deactivateUserAccountDto: DeactivateUserAccountDto) =>
  axiosInstance
    .post<IHttpResponse<boolean>>(`${baseAPIURL}/deactivate`, deactivateUserAccountDto)
    .then((res) => res.data);

export const getDeactivationStatus = () =>
  axiosInstance
    .get<IHttpResponse<DeactivationStatusDto>>(`${baseAPIURL}/deactivation-status`)
    .then((res) => res.data);
