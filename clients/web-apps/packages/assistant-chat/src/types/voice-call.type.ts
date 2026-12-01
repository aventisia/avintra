import type { VoiceCallSnapshot } from "@avplatform/voice-client";

export type {
  VoiceCallSnapshot,
  VoiceCallState,
  VoiceCaptionTurn,
  VoiceConsentDecision,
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
