import type { VoiceCallSnapshot } from "../types/voice-session.type";

export const toErrorMessage = (error: unknown, fallback: string): string => {
  if (typeof error === "string" && error.trim()) return error;
  if (error instanceof Error) {
    const data = (error as { response?: { data?: unknown } }).response?.data;
    if (typeof data === "string" && data.trim()) return data;
    if (error.message) return error.message;
  }
  return fallback;
};

export const createVoiceCallSnapshot = (): VoiceCallSnapshot => ({
  state: "idle",
  isActive: false,
  turns: [],
  callMs: 0,
  isMuted: false,
  error: null,
  conversationId: null,
  needsAudioResume: false,
  isReconnecting: false,
  consents: {},
  toolCallCueUrl: null,
  ambienceUrl: null,
  escalation: null,
  activeAgent: null,
  handover: null,
  connectionTiming: null,
  isNoiseFilterActive: null,
  sessionDurationMs: null,
});
