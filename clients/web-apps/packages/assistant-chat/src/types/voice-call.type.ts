import type { VoiceCallSnapshot } from "@avplatform/voice-client";

export type {
  VoiceAgentIdentity,
  VoiceAgentRole,
  VoiceCallSnapshot,
  VoiceCallState,
  VoiceCaptionTurn,
  VoiceConsentDecision,
  VoiceEscalationState,
  VoiceHandoverState,
  VoiceSessionError,
  VoiceToolCall,
  VoiceTurnLatency,
} from "@avplatform/voice-client";

export type VoiceCallController = VoiceCallSnapshot & {
  start: () => void;
  end: () => void;
  toggleMute: () => void;
  resumeAudio: () => void;
};
