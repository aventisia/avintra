import type { VoiceAudioSource, VoiceCallSnapshot } from "@avplatform/voice-client";

export type {
  VoiceAgentIdentity,
  VoiceAgentRole,
  VoiceAudioSource,
  VoiceCallSnapshot,
  VoiceCallState,
  VoiceCaptionTurn,
  VoiceConsentDecision,
  VoiceEscalationState,
  VoiceHandoverState,
  VoiceNoiseFilterStatus,
  VoiceSessionError,
  VoiceToolCall,
  VoiceTurnLatency,
} from "@avplatform/voice-client";

export type VoiceCallController = VoiceCallSnapshot & {
  start: () => void;
  end: () => void;
  toggleMute: () => void;
  resumeAudio: () => void;
  /** Live loudness per frequency band, lowest first, from 0 to 1; null while there is no audio. */
  readAudioBands: (source: VoiceAudioSource, bandCount: number) => number[] | null;
};
