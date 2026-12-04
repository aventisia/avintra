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
      // IMPORTANT NOTE: every 4xx/5xx is read here so each provider's own
      // explanation stays visible. The shared interceptor drops FastAPI
      // `detail` (object `title` or generic text), so 400s must not reject
      // through it.
      validateStatus: (status) => status < 500,
      silent: true,
    },
  );

  if (response.status >= 400) {
    throw new Error(readableImageDetail(response.data, response.status));
  }

  return response.data as ImageResponseDto;
};

/** Reads the llmpipeline failure reason for every provider and status shape. */
const readableImageDetail = (
  body: ImageResponseDto | { detail?: unknown } | string,
  status: number,
): string => {
  const fallback = `The image request failed (HTTP ${status}).`;
  // The llmpipeline answers HTTPException as JSON; a gateway may answer HTML or plain text.
  if (typeof body === "string") {
    const trimmed = body.trim();
    if (trimmed && !trimmed.startsWith("<"))
      return readImageDetailValue(trimmed) ?? trimmed.slice(0, 500) ?? fallback;
    return fallback;
  }
  const detail = (body as { detail?: unknown })?.detail;
  return readImageDetailValue(detail) ?? fallback;
};

/** Unpacks a FastAPI `detail` (string, list, or nested object) into one line. */
const readImageDetailValue = (detail: unknown): string | null => {
  if (typeof detail === "string" && detail.trim()) return detail.trim();
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === "string") return item.trim();
        if (item && typeof item === "object") {
          const record = item as { msg?: unknown; loc?: unknown };
          const msg = typeof record.msg === "string" ? record.msg.trim() : "";
          const loc = Array.isArray(record.loc)
            ? record.loc.filter((p) => p !== "body").join(".")
            : "";
          return loc && msg ? `${loc}: ${msg}` : msg || null;
        }
        return null;
      })
      .filter((part): part is string => Boolean(part));
    return parts.length > 0 ? parts.join("; ") : null;
  }
  if (detail && typeof detail === "object") {
    const record = detail as { message?: unknown; detail?: unknown; error?: unknown };
    for (const key of ["message", "detail", "error"] as const) {
      const found = readImageDetailValue(record[key]);
      if (found) return found;
    }
  }
  return null;
};

export { generateLLMResponse, generateSTTResponse, generateTTSResponse, generateImageResponse };
