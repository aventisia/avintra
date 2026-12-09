import { describe, expect, it } from "vitest";

import { describeMicrophoneFailure, describeTranscriptionFailure } from "../dictation-error.util";

const failedRequest = (status: number, data: unknown) => ({
  isAxiosError: true,
  response: { status, data },
});

describe("describeMicrophoneFailure", () => {
  it("gives each microphone problem its own message", () => {
    const messages = [
      "NotAllowedError",
      "NotFoundError",
      "NotReadableError",
      "NotSupportedError",
    ].map((name) => describeMicrophoneFailure({ name }));

    expect(new Set(messages).size).toBe(4);
    expect(messages[0]).toMatch(/Allow it for this site/);
  });
});

describe("describeTranscriptionFailure", () => {
  it("reports the platform model out of credits", () => {
    expect(
      describeTranscriptionFailure(failedRequest(400, { detail: "Insufficient credits." })),
    ).toBe("The platform's speech model is out of credits.");
  });

  it("reports an unavailable platform model only when the server says so", () => {
    const platformDown = failedRequest(503, {
      detail: "The platform speech model is unavailable.",
    });
    const gatewayDown = failedRequest(503, "<html>Service Unavailable</html>");

    expect(describeTranscriptionFailure(platformDown)).toBe(
      "The platform's speech model is unavailable.",
    );
    expect(describeTranscriptionFailure(gatewayDown)).toBe(
      "The speech service could not be reached. Try again.",
    );
  });

  it("does not blame the platform for an unsupported workspace model", () => {
    const unsupported = failedRequest(400, { detail: "Unsupported model 'x' for provider 'y'." });

    expect(describeTranscriptionFailure(unsupported)).toBe("The speech model is unavailable.");
  });

  it("shows the provider's reason when it rejected the recording", () => {
    const rejected = failedRequest(502, {
      detail: "The speech provider rejected the recording: audio too short.",
    });

    expect(describeTranscriptionFailure(rejected)).toBe(
      "The speech provider rejected the recording: audio too short.",
    );
  });

  it("says the service could not be reached for a gateway page, a server error, or no response", () => {
    const unreachable = [
      failedRequest(502, "<html>Bad Gateway</html>"),
      failedRequest(500, { detail: "Error in speech-to-text transcription." }),
      { isAxiosError: true },
    ].map(describeTranscriptionFailure);

    expect(new Set(unreachable)).toEqual(
      new Set(["The speech service could not be reached. Try again."]),
    );
  });

  it("keeps the generic message for an error that is not a failed request", () => {
    expect(describeTranscriptionFailure(new Error("boom"))).toBe(
      "Couldn't transcribe the recording.",
    );
  });
});
