import type { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";

import type {
  InsertTelephonyPhoneNumberDto,
  TelephonyPhoneNumberDto,
  UpdateTelephonyPhoneNumberDto,
} from "../dtos/telephony-phone-number.dto";
import type { TenantTelephonySettingDto } from "../dtos/tenant-telephony-setting.dto";
import type { UpdateTenantTelephonySettingDto } from "../dtos/update-tenant-telephony-setting.dto";

const baseAPIURL = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/voice/telephony`;

/**
 * Retrieves the tenant-wide Twilio telephony setting.
 */
export const getTenantTelephonySetting = () => {
  return axiosInstance
    .get<IHttpResponse<TenantTelephonySettingDto | null>>(`${baseAPIURL}/settings`)
    .then((res) => res.data);
};

/**
 * Updates the tenant-wide Twilio telephony setting.
 */
export const updateTenantTelephonySetting = (
  updateTenantTelephonySettingDto: UpdateTenantTelephonySettingDto,
) => {
  return axiosInstance
    .put<IHttpResponse<TenantTelephonySettingDto>>(
      `${baseAPIURL}/settings`,
      updateTenantTelephonySettingDto,
    )
    .then((res) => res.data);
};

/**
 * Retrieves list of phone numbers.
 */
export const getTelephonyPhoneNumbers = () => {
  return axiosInstance
    .get<IHttpResponse<TelephonyPhoneNumberDto[]>>(`${baseAPIURL}/numbers`)
    .then((res) => res.data);
};

/**
 * Retrieves a phone number by its ID.
 */
export const getTelephonyPhoneNumber = (id: string) => {
  return axiosInstance
    .get<IHttpResponse<TelephonyPhoneNumberDto>>(`${baseAPIURL}/numbers/${id}`)
    .then((res) => res.data);
};

/**
 * Inserts a new phone number.
 */
export const createTelephonyPhoneNumber = (
  insertTelephonyPhoneNumberDto: InsertTelephonyPhoneNumberDto,
) => {
  return axiosInstance
    .post<IHttpResponse<TelephonyPhoneNumberDto>>(
      `${baseAPIURL}/numbers`,
      insertTelephonyPhoneNumberDto,
    )
    .then((res) => res.data);
};

/**
 * Updates an existing phone number.
 */
export const updateTelephonyPhoneNumber = (
  updateTelephonyPhoneNumberDto: UpdateTelephonyPhoneNumberDto,
) => {
  return axiosInstance
    .put<IHttpResponse<TelephonyPhoneNumberDto>>(
      `${baseAPIURL}/numbers`,
      updateTelephonyPhoneNumberDto,
    )
    .then((res) => res.data);
};

/**
 * Deletes an existing phone number.
 */
export const deleteTelephonyPhoneNumber = (id: string) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${baseAPIURL}/numbers/${id}`)
    .then((res) => res.data);
};

/**
 * Applies the inbound voice webhook to a mapped Twilio number.
 */
export const connectTelephonyPhoneNumber = (id: string) => {
  return axiosInstance
    .post<IHttpResponse<TelephonyPhoneNumberDto>>(`${baseAPIURL}/numbers/${id}/connect`)
    .then((res) => res.data);
};
