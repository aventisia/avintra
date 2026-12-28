import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioConfigHeaders } from "@/utils/space-headers";

import {
  LanguagesResponseDto,
  VoiceCatalogQueryDto,
  VoiceCatalogVoicesQueryDto,
  VoicesResponseDto,
} from "../dtos/voice-catalog.dto";

const baseAPIURL: string = `${import.meta.env.VITE_LLMPIPELINE_API_PATH}`;

// IMPORTANT NOTE: catalog failures drive inline Retry states, so these calls own
// their errors instead of raising global toasts or rewriting the error shape.
const catalogRequestConfig = {
  ownsErrors: true,
} as const;

/** Lists the voices a provider/model exposes for the selected language and voice capability. */
export const listVoices = (queryDto: VoiceCatalogVoicesQueryDto) => {
  return axiosInstance
    .get<VoicesResponseDto>(`${baseAPIURL}/v2/llm/voices`, {
      ...catalogRequestConfig,
      headers: getStudioConfigHeaders(),
      params: queryDto,
    })
    .then((res) => res.data);
};

/** Lists the languages a provider/model supports for the given voice capability. */
export const listLanguages = (queryDto: VoiceCatalogQueryDto) => {
  return axiosInstance
    .get<LanguagesResponseDto>(`${baseAPIURL}/v2/llm/languages`, {
      ...catalogRequestConfig,
      headers: getStudioConfigHeaders(),
      params: queryDto,
    })
    .then((res) => res.data);
};
