import { describe, expect, it } from "vitest";

import { decodeModelKey, encodeModelKey } from "../model-key.util";

describe("model key", () => {
  it("round-trips a provider and model", () => {
    expect(decodeModelKey(encodeModelKey("openai", "gpt-4o"))).toEqual({
      provider: "openai",
      model: "gpt-4o",
    });
  });

  it("keeps single colons that are part of the model id", () => {
    expect(decodeModelKey(encodeModelKey("bedrock", "anthropic.claude-v2:1"))).toEqual({
      provider: "bedrock",
      model: "anthropic.claude-v2:1",
    });
  });

  it("returns null for a key without a separator", () => {
    expect(decodeModelKey("gpt-4o")).toBeNull();
  });
});
