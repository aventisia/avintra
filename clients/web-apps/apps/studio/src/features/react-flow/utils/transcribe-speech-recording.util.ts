import { STTRequestDto } from "@/features/dynamic-config-panel/dtos/stt-model-dto";
import { fileToDataUrl } from "@/features/dynamic-config-panel/utils/file-to-data-url";
import { ModelConfigType } from "@/types/model-config-type";

import { transcribeSpeechToText } from "../voice/apis/voice-apis";

type SpeechContext = {
  stt: ModelConfigType;
  refId: string;
  refName: string;
  language?: string | null;
};

export const transcribeSpeechRecording = async (
  audio: Blob,
  { stt, refId, refName, language }: SpeechContext,
): Promise<string> => {
  const request: STTRequestDto = {
    input: await fileToDataUrl(audio),
    input_mode: "file",
    provider: stt.provider,
    model: stt.model,
    audio_format: audio.type || "audio/webm",
    language: language ?? null,
    stream: false,
    credential_name: stt.credential_name || null,
    ref_type: "Agent",
    ref_id: refId,
    ref_name: refName,
    action: "AgentExecution",
  };
  const response = await transcribeSpeechToText(request);
  const transcript = response.output?.trim();
  if (!transcript) throw new Error(response.error ?? "No speech was detected.");
  return transcript;
};
