import { axiosInstance } from "@avplatform/ui/lib";

import { STTRequestDto, STTResponseDto } from "@/features/dynamic-config-panel/dtos/stt-model-dto";
import { getStudioConfigHeaders } from "@/utils/space-headers";

const baseAPIURL: string = `${import.meta.env.VITE_LLMPIPELINE_API_PATH}`;

/** Transcribes recorded audio to text through the llmpipeline STT route. */
export const transcribeSpeechToText = (requestDto: STTRequestDto) => {
  return axiosInstance
    .post<STTResponseDto>(`${baseAPIURL}/v2/llm/stt/transcribe`, requestDto, {
      headers: getStudioConfigHeaders(),
    })
    .then((res) => res.data);
};
