export type VoiceRecordingStatus = "not_required" | "processing" | "redacted" | "failed";

export interface VoiceRecordingDto {
  /** Short-lived read-only URL for the stored recording. */
  url: string;

  /** URL lifetime in seconds. */
  expiresIn: number;

  /** Redaction status. */
  status?: VoiceRecordingStatus | null;

  /** When the recorded audio began; absent for recordings made before this field existed. */
  startedAt?: string | null;
}
