import type { AudioCaptureOptions } from "livekit-client";

import type { VoiceNoiseCancellation, VoiceSessionError } from "../types/voice-session.type";

/**
 * Maps the resolved noise-cancellation mode to browser capture constraints.
 *
 * IMPORTANT NOTE: echo cancellation stays on in every mode; without it the
 * agent hears its own playback as caller speech. `standard` filters the call on
 * the server, so browser suppression stays off: filtering twice distorts speech.
 */
export const captureOptionsFor = (mode: VoiceNoiseCancellation): AudioCaptureOptions => {
  return {
    noiseSuppression: mode === "auto",
    echoCancellation: true,
    autoGainControl: mode === "auto" || mode === "standard",
  };
};

const microphoneError = (code: string, message: string): VoiceSessionError => ({
  code,
  message,
  retryable: true,
});

const BLOCKED_ERRORS = new Set(["NotAllowedError", "SecurityError", "PermissionDeniedError"]);
const MISSING_ERRORS = new Set(["NotFoundError", "OverconstrainedError", "DevicesNotFoundError"]);
const BUSY_ERRORS = new Set(["NotReadableError", "AbortError", "TrackStartError"]);

/** Turns a `getUserMedia` failure into a message that says what the caller can do. */
export const toMicrophoneError = (error: unknown): VoiceSessionError => {
  const name = error instanceof Error ? error.name : "";
  if (BLOCKED_ERRORS.has(name)) {
    return microphoneError(
      "microphone_blocked",
      "Microphone access is blocked. Allow the microphone for this site in your browser settings, then start the call again.",
    );
  }
  if (MISSING_ERRORS.has(name)) {
    return microphoneError(
      "microphone_not_found",
      "No microphone was found. Connect a microphone, then start the call again.",
    );
  }
  if (BUSY_ERRORS.has(name)) {
    return microphoneError(
      "microphone_busy",
      "The microphone is in use by another app or could not start. Close other apps using it, then try again.",
    );
  }
  return microphoneError(
    "microphone_failed",
    "The microphone could not be started. Check your microphone, then try again.",
  );
};

export const MICROPHONE_LOST_ERROR = microphoneError(
  "microphone_lost",
  "The microphone stopped working. Check that it is connected, then unmute to keep talking.",
);

/** Asks for the microphone once and releases it; resolves to the problem, or null when usable. */
export const checkMicrophoneAccess = async (): Promise<VoiceSessionError | null> => {
  const mediaDevices = typeof navigator === "undefined" ? undefined : navigator.mediaDevices;
  if (!mediaDevices?.getUserMedia) {
    return microphoneError(
      "microphone_unavailable",
      "This browser cannot use a microphone on this page. Open it over HTTPS in a current browser.",
    );
  }

  try {
    const stream = await mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((track) => track.stop());
    return null;
  } catch (error) {
    return toMicrophoneError(error);
  }
};
