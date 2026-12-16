import { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getSpaceHeaders } from "@/utils/space-headers";

import { VoiceRecordingDto } from "../dtos/voice-recording.dto";

const voiceRecordingAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/voice/sessions`;

/**
 * Retrieves the short-lived download URL for one voice conversation recording.
 */
export const getConversationRecording = (conversationId: string) => {
  return axiosInstance
    .get<IHttpResponse<VoiceRecordingDto | null>>(
      `${voiceRecordingAPIURL}/${conversationId}/recording`,
      {
        headers: getSpaceHeaders(),
      },
    )
    .then((res) => res.data);
};
