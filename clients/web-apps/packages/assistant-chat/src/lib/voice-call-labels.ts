import type {
  VoiceCallState,
  VoiceConsentDecision,
  VoiceEscalationState,
  VoiceHandoverState,
  VoiceNoiseFilterStatus,
} from "../types/voice-call.type";

export const VOICE_CALL_STATE_LABELS: Record<VoiceCallState, string> = {
  idle: "Ready",
  connecting: "Connecting…",
  listening: "Listening to you…",
  thinking: "Processing…",
  speaking: "Agent speaking…",
  transferred: "A person is handling this call",
  ended: "Call ended",
  error: "Call failed",
};

export const VOICE_NOISE_FILTER_LABELS: Record<VoiceNoiseFilterStatus, string> = {
  learning: "Waiting to hear your voice",
  on: "On",
  behind: "Not filtering: server is busy",
  off: "Off: server unavailable or at its limit",
};

export const VOICE_CONSENT_LABELS: Record<VoiceConsentDecision, string> = {
  pending: "Waiting for recording consent…",
  unclear: "Waiting for recording consent…",
  granted: "This call is being recorded.",
  declined: "Recording declined; this call is not recorded.",
  withdrawn: "Recording stopped and deleted.",
  expired: "Recording consent expired; this call is not recorded.",
  grant_failed: "Recording unavailable.",
};

const formatEscalationChain = (escalation: VoiceEscalationState): string => {
  if (escalation.fallbackChain.length <= 1) return "";
  const chain = escalation.fallbackChain.join(" → ");
  return ` (${chain})`;
};

/** One line describing the latest handoff attempt in the test console. */
export const formatVoiceEscalationStatus = (escalation: VoiceEscalationState): string => {
  const who = escalation.label || "a person";
  switch (escalation.phase) {
    case "dialing":
      return `Handing off to ${who}…${formatEscalationChain(escalation)}`;
    case "simulated":
      return `Simulated handoff → ${who} (${escalation.destinationType === "sip" ? "SIP" : "phone"})${formatEscalationChain(escalation)}`;
    case "connected":
      return escalation.humanIdentity
        ? `Connected to ${who} (${escalation.humanIdentity})`
        : `Connected to ${who}`;
    case "transferred":
      return escalation.humanIdentity
        ? `A person is handling this call (${escalation.humanIdentity})`
        : `A person is handling this call`;
    case "declined":
      return `Handoff to ${who} was declined`;
    case "ended":
      return `The person handling this call left; the assistant is back`;
    case "failed":
      return escalation.reason
        ? `Handoff to ${who} failed (${escalation.reason})`
        : `Handoff to ${who} failed`;
  }
};

/** One line describing the live Agent2Agent handover. */
export const formatVoiceHandoverStatus = (handover: VoiceHandoverState): string => {
  const to = handover.to.name || "the other agent";
  switch (handover.phase) {
    case "started":
      return `Handing over to ${to}…`;
    case "completed":
      return `${to} is now handling this call.`;
    case "failed":
      return handover.message
        ? `Could not hand over to ${to}: ${handover.message}`
        : `Could not hand over to ${to}.`;
    case "expired":
      return `The handover to ${to} timed out.`;
    case "reask":
      return (handover.attempt ?? 0) > 1
        ? `Still confirming handover to ${to} (attempt ${handover.attempt})…`
        : `Confirm the handover to ${to}…`;
  }
};
