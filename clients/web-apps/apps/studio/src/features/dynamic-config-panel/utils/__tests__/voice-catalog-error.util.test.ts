import { AxiosError, AxiosHeaders } from "axios";
import { describe, expect, it } from "vitest";

import { parseVoiceCatalogError } from "../voice-catalog-error.util";

const axiosFailure = (status: number | undefined, data?: unknown) => {
  const request = { headers: new AxiosHeaders(), url: "/v2/llm/voices" };
  const response =
    status === undefined
      ? undefined
      : {
          status,
          statusText: "",
          headers: new AxiosHeaders(),
          config: { headers: new AxiosHeaders() },
          data,
        };
  return new AxiosError("request failed", undefined, request, undefined, response as never);
};

describe("parseVoiceCatalogError", () => {
  it("classifies invalid credentials and keeps the backend detail", () => {
    expect(
      parseVoiceCatalogError(axiosFailure(400, { detail: "No valid credentials found." })),
    ).toEqual({
      kind: "credentials",
      message: "No valid credentials found.",
    });
    expect(
      parseVoiceCatalogError(
        axiosFailure(400, {
          detail: "The ElevenLabs credential was rejected. Check the selected credential.",
        }),
      ),
    ).toEqual({
      kind: "credentials",
      message: "The ElevenLabs credential was rejected. Check the selected credential.",
    });
    expect(parseVoiceCatalogError(axiosFailure(401, { detail: "Unauthorized" }))).toEqual({
      kind: "credentials",
      message: "Unauthorized",
    });
  });

  it("classifies rate limits and outages distinctly", () => {
    expect(parseVoiceCatalogError(axiosFailure(429, { detail: "Try again later." }))).toEqual({
      kind: "rate_limit",
      message: "Try again later.",
    });
    expect(
      parseVoiceCatalogError(
        axiosFailure(502, { detail: "The Gemini voice catalog is unavailable. Try again later." }),
      ),
    ).toEqual({
      kind: "unavailable",
      message: "The Gemini voice catalog is unavailable. Try again later.",
    });
    expect(parseVoiceCatalogError(axiosFailure(undefined))).toEqual({
      kind: "unavailable",
      message: "The provider catalog is unavailable. Try again later.",
    });
  });

  it("classifies provider request rejections separately", () => {
    expect(
      parseVoiceCatalogError(
        axiosFailure(400, {
          detail: "Language 'xx' is not supported by provider 'openai' for model 'tts-1'.",
        }),
      ),
    ).toEqual({
      kind: "request",
      message: "Language 'xx' is not supported by provider 'openai' for model 'tts-1'.",
    });
    expect(
      parseVoiceCatalogError(axiosFailure(422, { detail: [{ msg: "language is required" }] })),
    ).toEqual({
      kind: "request",
      message: "language is required",
    });
  });

  it("falls back to a kind default message when the response has no usable detail", () => {
    expect(parseVoiceCatalogError(axiosFailure(502, "<html>Bad Gateway</html>"))).toEqual({
      kind: "unavailable",
      message: "The provider catalog is unavailable. Try again later.",
    });
    expect(parseVoiceCatalogError(axiosFailure(400, { title: "" }))).toEqual({
      kind: "request",
      message: "The provider rejected this catalog request.",
    });
    expect(parseVoiceCatalogError("No valid credentials found.")).toEqual({
      kind: "credentials",
      message: "No valid credentials found.",
    });
  });
});
