import { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getConfigHeaders as getSpaceHeaders } from "@/utils/space-headers";

import {
  TenantVoiceSettingsDto,
  TenantVoiceSettingsUpdateDto,
} from "../dtos/tenant-voice-settings.dto";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/tenant-voice-settings`;

/** Retrieves the effective Home chat voice settings for the current workspace member. */
export const getVoiceSettings = () =>
  axiosInstance
    .get<IHttpResponse<TenantVoiceSettingsDto>>(baseAPIURL, { headers: getSpaceHeaders() })
    .then((res) => res.data);

/** Saves the workspace's Home chat voice settings. Tenant admins only. */
export const saveVoiceSettings = (payload: TenantVoiceSettingsUpdateDto) =>
  axiosInstance
    .put<IHttpResponse<TenantVoiceSettingsDto>>(baseAPIURL, payload, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
