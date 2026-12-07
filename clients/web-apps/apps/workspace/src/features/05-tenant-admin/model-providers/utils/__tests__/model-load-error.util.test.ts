import { AxiosError } from "axios";
import { describe, expect, it } from "vitest";

import { toLoadModelsErrorMessage } from "../model-load-error.util";

const axiosErrorWith = (data: unknown) => {
  const error = new AxiosError("Request failed");
  error.response = { data, status: 400, statusText: "", headers: {}, config: {} as never };
  return error;
};

describe("toLoadModelsErrorMessage", () => {
  it("shows the pipeline's detail", () => {
    expect(
      toLoadModelsErrorMessage(
        axiosErrorWith({ detail: "OpenRouter rejected the provided credential." }),
      ),
    ).toBe("OpenRouter rejected the provided credential.");
  });

  it.each([axiosErrorWith({}), axiosErrorWith({ detail: "  " }), new Error("boom"), undefined])(
    "falls back to a generic message",
    (error) => {
      expect(toLoadModelsErrorMessage(error)).toBe("Failed to load models.");
    },
  );
});
