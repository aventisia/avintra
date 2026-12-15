import { useLiveVoiceCall } from "@avplatform/assistant-chat";

import { createVoiceSession, endVoiceSession } from "../apis/voice-session.apis";

/** Live call controller for a published VoiceAgent version, shared by the call screen and dialog. */
export const useAssistVoiceCall = (flowVersionId: string) =>
  useLiveVoiceCall({
    flowVersionId,
    mode: "live",
    createSession: async (request, signal) => {
      const response = await createVoiceSession({ ...request, mode: "live" }, signal);
      if (!response.data)
        throw new Error(response.message || "Voice session could not be started.");
      return response.data;
    },
    endSession: endVoiceSession,
  });
