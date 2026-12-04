import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioConfigHeaders } from "@/utils/space-headers";

import { ImageRequestDto, ImageResponseDto } from "../dtos/image-model.dto";
import { LLMRequestDto, LLMResponseDto } from "../dtos/llm-providers-dto";
import { STTRequestDto, STTResponseDto } from "../dtos/stt-model-dto";
import { TTSRequestDto, TTSResponseDto } from "../dtos/tts-model-dto";
import {
  VideoJobContentDto,
  VideoJobStatusDto,
  VideoOptionsDto,
  VideoStartRequestDto,
} from "../dtos/video-model.dto";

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

/** Starts a video generation job and returns its id with the first status. */
const startVideoResponse = async (obj: VideoStartRequestDto) => {
  const response = await axiosInstance.post<VideoJobStatusDto | { detail?: unknown } | string>(
    `${baseAPIURL}/v2/llm/videos/generate`,
    obj,
    {
      headers: getStudioConfigHeaders(),
      timeout: 60000,
      // IMPORTANT NOTE: read 5xx bodies here so the provider's explanation stays
      // visible instead of the generic Axios "Request failed with status code".
      validateStatus: (status) => status < 400 || status >= 500,
      silent: true,
    },
  );
  if (response.status >= 400) {
    throw new Error(readableVideoDetail(response.data, response.status));
  }
  return response.data as VideoJobStatusDto;
};

/** Reads one video job status without surfacing 5xx through the global toast. */
const getVideoStatusResponse = async (jobId: string) => {
  const response = await axiosInstance.get<VideoJobStatusDto | { detail?: unknown } | string>(
    `${baseAPIURL}/v2/llm/videos/${jobId}`,
    {
      headers: getStudioConfigHeaders(),
      timeout: 30000,
      validateStatus: (status) => status < 400 || status >= 500,
      silent: true,
    },
  );
  if (response.status >= 400) {
    throw new Error(readableVideoDetail(response.data, response.status));
  }
  return response.data as VideoJobStatusDto;
};

/** Collects a finished clip as a stored workspace file reference. */
const getVideoContentResponse = async (jobId: string) => {
  const response = await axiosInstance.get<VideoJobContentDto | { detail?: unknown } | string>(
    `${baseAPIURL}/v2/llm/videos/${jobId}/content`,
    {
      headers: getStudioConfigHeaders(),
      timeout: 5 * 60000,
      validateStatus: (status) => status < 400 || status >= 500,
      silent: true,
    },
  );
  if (response.status >= 400) {
    throw new Error(readableVideoDetail(response.data, response.status));
  }
  return response.data as VideoJobContentDto;
};

/** Stops waiting on a video job; the provider job may still finish and be billed. */
const cancelVideoResponse = async (jobId: string) => {
  const response = await axiosInstance.post<VideoJobStatusDto | { detail?: unknown } | string>(
    `${baseAPIURL}/v2/llm/videos/${jobId}/cancel`,
    {},
    {
      headers: getStudioConfigHeaders(),
      timeout: 30000,
      validateStatus: (status) => status < 400 || status >= 500,
      silent: true,
    },
  );
  if (response.status >= 400) {
    throw new Error(readableVideoDetail(response.data, response.status));
  }
  return response.data as VideoJobStatusDto;
};

/** Lists the duration, shape and quality options for the selected video model. */
const getVideoOptionsResponse = async (provider: string, model: string) => {
  const response = await axiosInstance.get<VideoOptionsDto>(`${baseAPIURL}/v2/llm/videos/options`, {
    headers: getStudioConfigHeaders(),
    params: { provider, model },
    timeout: 30000,
  });
  return response.data;
};

/** Unwraps a 4xx validation list, nested provider detail or expired-job 404 into one line. */
function readableVideoDetail(body: unknown, status: number): string {
  if (typeof body === "string" && body.trim() && !body.trimStart().startsWith("<")) {
    return body.trim();
  }
  const detail = (body as { detail?: unknown })?.detail;
  const flat = readVideoDetailValue(detail);
  if (flat) return flat;
  return `The video request failed (HTTP ${status}).`;
}

function readVideoDetailValue(value: unknown): string | null {
  if (typeof value === "string") {
    const trimmed = value.trim();
    return trimmed ? trimmed : null;
  }
  if (Array.isArray(value)) {
    for (const item of value) {
      if (typeof item === "string" && item.trim()) return item.trim();
      if (item && typeof item === "object") {
        const msg = readVideoDetailValue((item as { msg?: unknown }).msg ?? item);
        if (msg) return msg;
      }
    }
    return null;
  }
  if (value && typeof value === "object") {
    const record = value as Record<string, unknown>;
    for (const key of ["message", "detail", "error"]) {
      if (key in record) {
        const found = readVideoDetailValue(record[key]);
        if (found) return found;
      }
    }
  }
  return null;
}

export {
  generateLLMResponse,
  generateSTTResponse,
  generateTTSResponse,
  generateImageResponse,
  startVideoResponse,
  getVideoStatusResponse,
  getVideoContentResponse,
  cancelVideoResponse,
  getVideoOptionsResponse,
};
