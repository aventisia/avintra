import { beforeEach, describe, expect, it, vi } from "vitest";

import { listLanguages, listVoices } from "../voice-catalog.apis";

const { get, getStudioConfigHeaders } = vi.hoisted(() => ({
  get: vi.fn(),
  getStudioConfigHeaders: vi.fn(),
}));

vi.mock("@avplatform/ui/lib", () => ({
  axiosInstance: { get },
}));

vi.mock("@/utils/space-headers", () => ({
  getStudioConfigHeaders,
}));

describe("voice catalog api client", () => {
  beforeEach(() => {
    get.mockReset();
    getStudioConfigHeaders.mockReset();
    get.mockResolvedValue({ data: {} });
  });

  it("reads the current space and environment headers for every catalog request", async () => {
    getStudioConfigHeaders
      .mockReturnValueOnce({ "X-Space-Id": "space-a", "X-Env-Type": "dev" })
      .mockReturnValueOnce({ "X-Space-Id": "space-b", "X-Env-Type": "prod" });
    const query = {
      provider: "openai",
      model: "gpt-4o-mini-tts",
      capability: "tts" as const,
    };

    await listLanguages(query);
    await listVoices({ ...query, language: "en" });

    expect(getStudioConfigHeaders).toHaveBeenCalledTimes(2);
    expect(get).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining("/v2/llm/languages"),
      expect.objectContaining({
        headers: { "X-Space-Id": "space-a", "X-Env-Type": "dev" },
        ownsErrors: true,
        params: query,
      }),
    );
    expect(get).toHaveBeenNthCalledWith(
      2,
      expect.stringContaining("/v2/llm/voices"),
      expect.objectContaining({
        headers: { "X-Space-Id": "space-b", "X-Env-Type": "prod" },
        ownsErrors: true,
        params: { ...query, language: "en" },
      }),
    );
  });
});
