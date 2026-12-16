import type { VoiceCallState } from "@avplatform/voice-client";

/** Header dot tone for one widget call state. */
export type WidgetStatusTone = "idle" | "live" | "warn" | "bad" | "muted";

/** Stage look for the widget orb; muted only overrides while listening. */
export type WidgetOrbLook = VoiceCallState | "muted";

/** Lit stage pill for the widget phase track; null when no stage applies. */
export type WidgetActivePhase = "listening" | "thinking" | "speaking" | null;

/** Short call labels for the widget header and stage; muted only overrides while listening. */
export const getWidgetStatusLabel = (
  state: VoiceCallState,
  isReconnecting: boolean,
  isMuted: boolean,
  isActive: boolean,
): string => {
  if (isReconnecting) return "Reconnecting…";
  if (isMuted && isActive && state === "listening") return "Muted";
  switch (state) {
    case "connecting":
      return "Connecting…";
    case "listening":
      return "Listening";
    case "thinking":
      return "Processing";
    case "speaking":
      return "Speaking";
    case "transferred":
      return "A person is handling this call";
    case "ended":
      return "Call ended";
    case "error":
      return "Could not connect";
    default:
      return "Ready when you are";
  }
};

/** Status dot tone for the widget header; muted only overrides while listening. */
export const getWidgetStatusTone = (
  state: VoiceCallState,
  isReconnecting: boolean,
  isMuted: boolean,
  isActive: boolean,
): WidgetStatusTone => {
  if (state === "error") return "bad";
  if (isReconnecting) return "warn";
  if (isMuted && isActive && state === "listening") return "muted";
  if (state === "idle" || state === "ended") return "idle";
  return "live";
};

/** Orb look for the widget stage; a muted open microphone falls back to neutral. */
export const getWidgetOrbLook = (
  state: VoiceCallState,
  isMuted: boolean,
  isActive: boolean,
): WidgetOrbLook => (isMuted && isActive && state === "listening" ? "muted" : state);

/** Lit stage pill for the widget phase track; null when no stage applies. */
export const getWidgetActivePhase = (
  state: VoiceCallState,
  isMuted: boolean,
  isActive: boolean,
  isReconnecting: boolean,
): WidgetActivePhase => {
  if (!isActive || isReconnecting) return null;
  if (isMuted && state === "listening") return null;
  if (state === "listening" || state === "thinking" || state === "speaking") return state;
  return null;
};

/** Empty transcript hint for the widget conversation. */
export const getWidgetEmptyHint = (state: VoiceCallState, agentName: string): string => {
  switch (state) {
    case "connecting":
      return `Connecting you with ${agentName}…`;
    case "listening":
      return `Go ahead — ${agentName} is listening.`;
    case "thinking":
      return `${agentName} is processing…`;
    case "speaking":
      return `${agentName} is speaking…`;
    case "transferred":
      return "A person is handling this call.";
    case "ended":
      return "Call ended. Start again to keep talking.";
    case "error":
      return "The call could not connect. Use Call again to retry.";
    default:
      return `Start a call to talk with ${agentName}.`;
  }
};
