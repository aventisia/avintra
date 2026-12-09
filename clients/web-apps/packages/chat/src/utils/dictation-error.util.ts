type FailedRequest = {
  isAxiosError?: boolean;
  response?: { status?: number; data?: { detail?: unknown } | string };
};

const MICROPHONE_BLOCKED =
  "Microphone access is blocked. Allow it for this site in your browser settings, then try again.";
const MICROPHONE_MISSING = "No microphone was found. Connect one and try again.";
const MICROPHONE_BUSY = "The microphone is in use by another app. Close it and try again.";
const BROWSER_CANNOT_RECORD = "This browser can't record audio.";

const PLATFORM_MODEL_OUT_OF_CREDITS = "The platform's speech model is out of credits.";
const PLATFORM_MODEL_UNAVAILABLE = "The platform's speech model is unavailable.";
const SPEECH_MODEL_UNAVAILABLE = "The speech model is unavailable.";
const SERVICE_UNREACHABLE = "The speech service could not be reached. Try again.";
const UNKNOWN_FAILURE = "Couldn't transcribe the recording.";

/** Says what to do about a failed microphone request or recorder start. */
export const describeMicrophoneFailure = (error: unknown) => {
  switch ((error as { name?: string } | null)?.name) {
    case "NotAllowedError":
    case "SecurityError":
    case "PermissionDeniedError":
      return MICROPHONE_BLOCKED;
    case "NotFoundError":
    case "DevicesNotFoundError":
    case "OverconstrainedError":
      return MICROPHONE_MISSING;
    case "NotReadableError":
    case "TrackStartError":
    case "AbortError":
      return MICROPHONE_BUSY;
    default:
      return BROWSER_CANNOT_RECORD;
  }
};

/** Turns a failed speech-to-text request into one short message for the user. */
export const describeTranscriptionFailure = (error: unknown) => {
  const { isAxiosError, response } = (error ?? {}) as FailedRequest;
  if (!isAxiosError) return UNKNOWN_FAILURE;

  const detail = typeof response?.data === "object" ? response.data.detail : undefined;
  const reason = typeof detail === "string" ? detail : "";

  if (response?.status === 400) {
    if (reason.startsWith("Insufficient credits")) return PLATFORM_MODEL_OUT_OF_CREDITS;
    if (reason.startsWith("Unsupported model")) return SPEECH_MODEL_UNAVAILABLE;
    return UNKNOWN_FAILURE;
  }
  if (response?.status === 503 && reason.startsWith("The platform speech model"))
    return PLATFORM_MODEL_UNAVAILABLE;
  if (response?.status === 502 && reason) return reason;
  return SERVICE_UNREACHABLE;
};
