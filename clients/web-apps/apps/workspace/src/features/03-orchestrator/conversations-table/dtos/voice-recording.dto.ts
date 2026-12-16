/** Known recording redaction states returned by the voice sessions API. */
export type VoiceRecordingStatus = "not_required" | "processing" | "redacted" | "failed";

/**
 * Short-lived download URL for one voice conversation recording.
 */
export interface VoiceRecordingDto {
  /**
   * Read-only recording URL.
   */
  url: string;

  /**
   * URL lifetime in seconds.
   */
  expiresIn: number;

  /**
   * Recording redaction status.
   */
  status?: VoiceRecordingStatus | null;

  /**
   * When the recorded audio began, in UTC; null for recordings made before this field existed.
   */
  startedAt?: string | null;
}
