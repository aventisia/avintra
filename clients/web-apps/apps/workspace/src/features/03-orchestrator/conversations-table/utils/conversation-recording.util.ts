import { isAxiosError } from "axios";

import type { VoiceRecordingDto } from "../dtos/voice-recording.dto";

export type ConversationRecordingState =
  | { kind: "playable"; url: string; expiresIn: number; startedAt?: string }
  | { kind: "pending" }
  | { kind: "none" };

const isStillProcessing = (error: unknown): boolean =>
  isAxiosError(error) && error.response?.status === 409;

const isMissing = (error: unknown): boolean =>
  isAxiosError(error) && error.response?.status === 404;

/** Terminal 409s (failed or unconfirmed redaction) never become playable, so they read as none. */
export const isTerminalRecordingError = (error: unknown): boolean => {
  if (!isAxiosError(error) || error.response?.status !== 409) return false;
  const data: unknown = error.response?.data;
  const message = typeof data === "string" ? data : (data as { message?: unknown } | null)?.message;
  return typeof message === "string" && (/failed/i.test(message) || /not confirmed/i.test(message));
};

/** Maps one recording response to its player state. */
export const toConversationRecording = (
  data: VoiceRecordingDto | null | undefined,
): ConversationRecordingState =>
  data?.url
    ? {
        kind: "playable",
        url: data.url,
        expiresIn: data.expiresIn,
        startedAt: data.startedAt ?? undefined,
      }
    : { kind: "none" };

/** Maps one recording failure to its player state, throwing when the error is unexpected. */
export const toConversationRecordingError = (
  error: unknown,
  gaveUpPolling: boolean,
): ConversationRecordingState => {
  if (isMissing(error)) return { kind: "none" };
  if (isTerminalRecordingError(error)) return { kind: "none" };
  if (isStillProcessing(error)) return gaveUpPolling ? { kind: "none" } : { kind: "pending" };
  throw error;
};
