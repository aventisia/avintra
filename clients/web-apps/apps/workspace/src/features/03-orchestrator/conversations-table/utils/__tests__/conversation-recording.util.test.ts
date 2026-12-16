import { describe, expect, it } from "vitest";

import {
  isTerminalRecordingError,
  toConversationRecording,
  toConversationRecordingError,
} from "../conversation-recording.util";

const axiosFailure = (status: number, data: unknown) =>
  ({ isAxiosError: true, response: { status, data } }) as never;

describe("toConversationRecording", () => {
  it("plays a response that carries a URL", () => {
    expect(toConversationRecording({ url: "https://cdn.example/r.mp3", expiresIn: 300 })).toEqual({
      kind: "playable",
      url: "https://cdn.example/r.mp3",
      expiresIn: 300,
    });
  });

  it("reads a missing or URL-less response as none", () => {
    expect(toConversationRecording(null)).toEqual({ kind: "none" });
    expect(toConversationRecording(undefined)).toEqual({ kind: "none" });
    expect(toConversationRecording({ url: "", expiresIn: 300 })).toEqual({ kind: "none" });
  });
});

describe("toConversationRecordingError", () => {
  it("reads a missing recording as none", () => {
    expect(
      toConversationRecordingError(axiosFailure(404, "Voice recording not found."), false),
    ).toEqual({ kind: "none" });
  });

  it("keeps polling while redaction is still running", () => {
    expect(
      toConversationRecordingError(
        axiosFailure(409, "Voice recording is still being processed."),
        false,
      ),
    ).toEqual({ kind: "pending" });
  });

  it("stops polling once the poll budget runs out", () => {
    expect(
      toConversationRecordingError(
        axiosFailure(409, "Voice recording is still being processed."),
        true,
      ),
    ).toEqual({ kind: "none" });
  });

  it("reads a failed or unconfirmed redaction as none instead of pending", () => {
    expect(
      toConversationRecordingError(axiosFailure(409, "Voice recording redaction failed."), false),
    ).toEqual({ kind: "none" });
    expect(
      toConversationRecordingError(
        axiosFailure(
          409,
          "Voice recording cannot be played because its redaction was not confirmed.",
        ),
        false,
      ),
    ).toEqual({ kind: "none" });
  });

  it("throws unexpected errors for the query error path", () => {
    expect(() => toConversationRecordingError(axiosFailure(500, "boom"), false)).toThrow();
    expect(() => toConversationRecordingError(new Error("boom"), false)).toThrow();
  });
});

describe("isTerminalRecordingError", () => {
  it("ignores non-409 errors", () => {
    expect(isTerminalRecordingError(axiosFailure(404, "Voice recording redaction failed."))).toBe(
      false,
    );
    expect(isTerminalRecordingError(new Error("boom"))).toBe(false);
  });
});
