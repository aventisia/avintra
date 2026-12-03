import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioConfigHeaders } from "@/utils/space-headers";

import { ImageRequestDto, ImageResponseDto } from "../dtos/image-model.dto";
import { LLMRequestDto, LLMResponseDto } from "../dtos/llm-providers-dto";
import { STTRequestDto, STTResponseDto } from "../dtos/stt-model-dto";
import { TTSRequestDto, TTSResponseDto } from "../dtos/tts-model-dto";

const baseAPIURL: string = `${import.meta.env.VITE_LLMPIPELINE_API_PATH}`;

const generateLLMResponse = (obj: LLMRequestDto) => {
  return axiosInstance
    .post<LLMResponseDto>(`${baseAPIURL}/llm/generate`, obj, {
      headers: getStudioConfigHeaders(),
    })
    .then((res) => res.data);
};

const generateSTTResponse = (obj: STTRequestDto) => {
  return axiosInstance
    .post<IHttpResponse<STTResponseDto>>(`${baseAPIURL}/stt/transcribe`, obj, {
      headers: getStudioConfigHeaders(),
    })
    .then((res) => res.data);
};

const generateTTSResponse = (obj: TTSRequestDto) => {
  return axiosInstance
    .post<IHttpResponse<TTSResponseDto>>(`${baseAPIURL}/tts/synthesize`, obj, {
      headers: getStudioConfigHeaders(),
    })
    .then((res) => res.data);
};

/** Generates a new image from a prompt, or edits the supplied reference images, via the llmpipeline. */
const generateImageResponse = async (obj: ImageRequestDto) => {
  const response = await axiosInstance.post<ImageResponseDto | { detail?: unknown } | string>(
    `${baseAPIURL}/v2/llm/images/generate`,
    obj,
    {
      headers: getStudioConfigHeaders(),
      // IMPORTANT NOTE: image models commonly take up to a minute, so the test
      // request must not inherit the default axios timeout.
      timeout: 5 * 60000,
      // IMPORTANT NOTE: 5xx responses are read here so the provider's explanation
      // stays visible; 400s reject through the shared interceptor and surface via
      // readableError's String(error) fallback.
      validateStatus: (status) => status < 400 || status >= 500,
    },
  );

  if (response.status >= 400) {
    // The llmpipeline answers HTTPException as plain text; a gateway may answer HTML.
    const body = response.data;
    if (typeof body === "string" && body.trim() && !body.trimStart().startsWith("<")) {
      throw new Error(body.trim());
    }
    const detail = (body as { detail?: unknown })?.detail;
    throw new Error(
      typeof detail === "string" && detail.trim()
        ? detail
        : `The image request failed (HTTP ${response.status}).`,
    );
  }

  return response.data as ImageResponseDto;
};

export { generateLLMResponse, generateSTTResponse, generateTTSResponse, generateImageResponse };
