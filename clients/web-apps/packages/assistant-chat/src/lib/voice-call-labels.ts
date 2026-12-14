import type {
  VoiceCallState,
  VoiceConsentDecision,
  VoiceEscalationState,
  VoiceHandoverState,
} from "../types/voice-call.type";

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

/** One line describing the latest handoff attempt in the test console. */
export const formatVoiceEscalationStatus = (escalation: VoiceEscalationState): string => {
  const who = escalation.label || "a person";
  switch (escalation.phase) {
    case "dialing":
      return `Handing off to ${who}…`;
    case "simulated":
      return `Simulated handoff → ${who} (${escalation.destinationType === "sip" ? "SIP" : "phone"})`;
    case "connected":
      return `Connected to ${who}`;
    case "failed":
      return `Handoff to ${who} failed`;
  }
};

/** One line describing the live manager handover. */
export const formatVoiceHandoverStatus = (handover: VoiceHandoverState): string => {
  const to = handover.to.name || "the manager";
  switch (handover.phase) {
    case "started":
      return `Handing over to ${to}…`;
    case "completed":
      return `${to} is now handling this call.`;
    case "failed":
      return `Could not hand over to ${to}.`;
  }
};
