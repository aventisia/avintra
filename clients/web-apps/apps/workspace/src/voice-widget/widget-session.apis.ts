import type { VoiceSessionResponse } from "@avplatform/voice-client";
import axios from "axios";

import type { WidgetConfig } from "./widget-config.util";

const toErrorMessage = (error: unknown): Error => {
  if (axios.isAxiosError(error)) {
    const data: unknown = error.response?.data;
    if (typeof data === "string") return new Error(data);
    if (data && typeof data === "object" && "message" in data && typeof data.message === "string")
      return new Error(data.message);
  }
  return error instanceof Error ? error : new Error("The voice session could not be started.");
};

/** Creates one anonymous widget session for the API key's agent. */
// IMPORTANT NOTE: raw axios with X-API-KEY is intentional; no user session exists so axiosInstance auth must not run.
export const createWidgetVoiceSession = async (
  config: WidgetConfig,
  signal: AbortSignal,
): Promise<VoiceSessionResponse> => {
  try {
    const response = await axios.post<{ data: VoiceSessionResponse }>(
      `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/voice/widget/sessions`,
      { variables: config.variables },
      {
        signal,
        headers: {
          "X-API-KEY": config.apiKey,
          "X-TENANT-ID": config.tenantId,
          "X-Widget-Origin": config.hostOrigin,
        },
      },
    );
    return response.data.data;
  } catch (error) {
    throw toErrorMessage(error);
  }
};

/**
 * Ends a widget voice session so hiding the widget releases its active session slot.
 */
export const endWidgetVoiceSession = async (
  config: WidgetConfig,
  conversationId: string,
): Promise<boolean> => {
  try {
    const response = await axios.post<{ data: boolean }>(
      `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/voice/widget/sessions/${encodeURIComponent(conversationId)}/end`,
      undefined,
      {
        headers: {
          "X-API-KEY": config.apiKey,
          "X-TENANT-ID": config.tenantId,
          "X-Widget-Origin": config.hostOrigin,
        },
        // IMPORTANT NOTE: the call also ends when the iframe is removed, and only
        // the fetch adapter can keep the request alive past unload.
        adapter: "fetch",
        fetchOptions: { keepalive: true },
      },
    );
    return response.data.data;
  } catch (error) {
    throw toErrorMessage(error);
  }
};
