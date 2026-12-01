import type { VoiceCallState, VoiceConsentDecision } from "../types/voice-call.type";

export const VOICE_CALL_STATE_LABELS: Record<VoiceCallState, string> = {
  idle: "Ready",
  connecting: "Connecting…",
  listening: "Listening to you…",
  thinking: "Processing…",
  speaking: "Agent speaking…",
  ended: "Call ended",
  error: "Call failed",
};

export const VOICE_CONSENT_LABELS: Record<VoiceConsentDecision, string> = {
  pending: "Waiting for recording consent…",
  unclear: "Waiting for recording consent…",
  granted: "This call is being recorded.",
  declined: "This call is not recorded.",
  withdrawn: "Recording stopped and deleted.",
  expired: "This call is not recorded.",
  grant_failed: "Recording unavailable.",
};
