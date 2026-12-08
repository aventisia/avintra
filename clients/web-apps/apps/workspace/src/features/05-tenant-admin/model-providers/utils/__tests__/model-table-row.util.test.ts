import { describe, expect, it } from "vitest";

import { LlmModelInfoDto } from "../../dtos/llm-provider-v2-dto";
import {
  buildModelTableRows,
  formatPricePerMillion,
  formatTokenCount,
  getModelFilterOptions,
} from "../model-table-row.util";

const model = (id: string, extra: Partial<LlmModelInfoDto> = {}): LlmModelInfoDto => ({
  id,
  ...extra,
});

describe("cache prices", () => {
  it("converts the cached read price and the cache write price in the metadata", () => {
    const [row] = buildModelTableRows({
      models: [
        model("a", {
          cache_read_input_token_cost: 0.0000003,
          metadata: { cache_creation_input_token_cost: 0.00000375 },
        }),
      ],
      enabledModelIds: [],
      pinnedModelIds: [],
    });
    expect(row.cacheReadPricePerMillion).toBeCloseTo(0.3);
    expect(row.cacheWritePricePerMillion).toBeCloseTo(3.75);
  });

  it("leaves them unset when the catalog lists none", () => {
    const [row] = buildModelTableRows({
      models: [model("a", { metadata: { cache_creation_input_token_cost: "x" } })],
      enabledModelIds: [],
      pinnedModelIds: [],
    });
    expect(row.cacheReadPricePerMillion).toBeUndefined();
    expect(row.cacheWritePricePerMillion).toBeUndefined();
  });
});

describe("buildModelTableRows", () => {
  const models = [model("a", { capability: "text" }), model("b"), model("c")];

  it("marks enabled rows and lists pinned models first", () => {
    const rows = buildModelTableRows({
      models,
      enabledModelIds: ["c"],
      pinnedModelIds: ["c"],
    });
    expect(rows.map((r) => [r.id, r.isEnabled])).toEqual([
      ["c", true],
      ["a", false],
      ["b", false],
    ]);
  });

  it("adds enabled models the catalog no longer returns as not listed", () => {
    const rows = buildModelTableRows({
      models,
      enabledModelIds: ["gone"],
      pinnedModelIds: ["gone"],
    });
    expect(rows[0]).toMatchObject({ id: "gone", isEnabled: true, isListed: false });
    expect(rows.filter((r) => !r.isListed)).toHaveLength(1);
  });

  it("converts token costs to a price per million tokens and keeps missing values undefined", () => {
    const [priced, unpriced] = buildModelTableRows({
      models: [
        model("p", { input_cost_per_token: 0.000003, max_input_tokens: 200000 }),
        model("u"),
      ],
      enabledModelIds: [],
      pinnedModelIds: [],
    });
    expect(priced.inputPricePerMillion).toBeCloseTo(3);
    expect(priced.contextWindow).toBe(200000);
    expect(unpriced.inputPricePerMillion).toBeUndefined();
    expect(unpriced.contextWindow).toBeUndefined();
  });

  it("reads modalities from the metadata, else from what the flags imply", () => {
    const [fromMetadata, derived] = buildModelTableRows({
      models: [
        model("m", { metadata: { supported_modalities: ["text", "image", "video"] } }),
        model("d", { capability: "text", supports_vision: true, supports_pdf_input: true }),
      ],
      enabledModelIds: [],
      pinnedModelIds: [],
    });
    expect(fromMetadata.modalities).toEqual(["Text", "Image", "Video"]);
    expect(derived.modalities).toEqual(["Text", "Image", "PDF"]);
  });
});

describe("getModelFilterOptions", () => {
  it("lists each type and modality once, sorted", () => {
    const options = getModelFilterOptions([
      model("a", { capability: "text", metadata: { supported_modalities: ["text", "image"] } }),
      model("b", { capability: "embedding", metadata: { supported_modalities: ["text"] } }),
    ]);
    expect(options.types.map((o) => o.value)).toEqual(["Embedding", "Text"]);
    expect(options.modalities.map((o) => o.value)).toEqual(["Image", "Text"]);
  });
});

describe("formatTokenCount", () => {
  it("abbreviates thousands and millions", () => {
    expect(formatTokenCount(8192)).toBe("8.2K");
    expect(formatTokenCount(200000)).toBe("200K");
    expect(formatTokenCount(1000000)).toBe("1M");
    expect(formatTokenCount(512)).toBe("512");
  });
});

describe("formatPricePerMillion", () => {
  it("trims trailing zeros and marks tiny prices", () => {
    expect(formatPricePerMillion(3)).toBe("$3");
    expect(formatPricePerMillion(0.25)).toBe("$0.25");
    expect(formatPricePerMillion(0.001)).toBe("<$0.01");
    expect(formatPricePerMillion(0)).toBe("$0");
  });
});
