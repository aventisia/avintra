import { describe, expect, it } from "vitest";

import {
  PUBLISH_RETRY_SAFE_MESSAGE,
  PUBLISH_TIMEOUT_MESSAGE,
  PUBLISH_UNAVAILABLE_MESSAGE,
} from "@/features/react-flow/constants/publish-flow.constant";

import { getPublishFailureMessage, isPublishOutcomeUnknownError } from "../publish-error.util";

describe("getPublishFailureMessage", () => {
  it("turns a client timeout into the not-published retry-safe message", () => {
    expect(
      getPublishFailureMessage({
        isAxiosError: true,
        code: "ECONNABORTED",
        message: "timeout of 120000ms exceeded",
      }),
    ).toBe(PUBLISH_TIMEOUT_MESSAGE);
  });

  it("keeps the backend failure text and adds retry safety once", () => {
    const backendMessage =
      "Cannot publish: the following tool(s) were not found in the Dev environment: tool 'x'.";

    expect(
      getPublishFailureMessage({
        isAxiosError: true,
        message: "Request failed with status code 403",
        response: { status: 403, data: backendMessage },
      }),
    ).toBe(`${backendMessage} ${PUBLISH_RETRY_SAFE_MESSAGE}`);
  });

  it("does not repeat retry safety when the backend already states it", () => {
    const backendMessage =
      "Failed to publish the flow version. The flow was not published; retrying is safe.";

    expect(
      getPublishFailureMessage({
        isAxiosError: true,
        message: "Request failed with status code 500",
        response: { status: 500, data: backendMessage },
      }),
    ).toBe(backendMessage);
  });

  it("hides a gateway HTML page and says the server could not finish", () => {
    expect(
      getPublishFailureMessage({
        isAxiosError: true,
        message: "Request failed with status code 504",
        response: { status: 504, data: "<html><body>Gateway Time-out</body></html>" },
      }),
    ).toBe(PUBLISH_UNAVAILABLE_MESSAGE);
  });

  it("falls back to retry safety for an unknown failure", () => {
    expect(getPublishFailureMessage({})).toBe(PUBLISH_RETRY_SAFE_MESSAGE);
  });

  it("turns a dropped connection into the timeout copy", () => {
    expect(
      getPublishFailureMessage({
        isAxiosError: true,
        code: "ERR_NETWORK",
        message: "Network Error",
      }),
    ).toBe(PUBLISH_TIMEOUT_MESSAGE);
  });
});

describe("isPublishOutcomeUnknownError", () => {
  it("treats timeouts and gateway failures as an unknown outcome", () => {
    expect(isPublishOutcomeUnknownError({ isAxiosError: true, code: "ECONNABORTED" })).toBe(true);
    expect(
      isPublishOutcomeUnknownError({
        isAxiosError: true,
        response: { status: 504, data: "<html></html>" },
      }),
    ).toBe(true);
  });

  it("treats a response lost without a status as an unknown outcome", () => {
    expect(
      isPublishOutcomeUnknownError({
        isAxiosError: true,
        code: "ERR_NETWORK",
        message: "Network Error",
      }),
    ).toBe(true);
  });

  it("keeps a definite backend rejection as a failure", () => {
    expect(isPublishOutcomeUnknownError({ isAxiosError: true, response: { status: 403 } })).toBe(
      false,
    );
    expect(isPublishOutcomeUnknownError({ isAxiosError: true, response: { status: 500 } })).toBe(
      false,
    );
  });
});
