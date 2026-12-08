import { describe, expect, it } from "vitest";

import { LlmModelInfoDto } from "../../dtos/llm-provider-v2-dto";
import { applyModelsEnabled, getShownSelection, orderPinnedFirst } from "../model-list.util";

const model = (id: string, capability?: string): LlmModelInfoDto => ({ id, capability });
const catalog = [model("a", "text"), model("b", "embedding"), model("c", "text"), model("d")];
const ids = (models: LlmModelInfoDto[]) => models.map((m) => m.id);

describe("orderPinnedFirst", () => {
  it("lists pinned models first and keeps the catalog order inside each group", () => {
    expect(ids(orderPinnedFirst(catalog, ["d", "b"]))).toEqual(["b", "d", "a", "c"]);
  });

  it("does not reorder when nothing is pinned", () => {
    expect(ids(orderPinnedFirst(catalog, []))).toEqual(["a", "b", "c", "d"]);
  });
});

describe("applyModelsEnabled", () => {
  const start = {
    enabledModelIds: ["a", "x"],
    enabledModels: [
      { modelId: "a", capability: null },
      { modelId: "x", capability: null },
    ],
  };

  it("enables only the given models and does not duplicate enabled ones", () => {
    const next = applyModelsEnabled(start, [model("a"), model("b", "text")], true);
    expect(next.enabledModelIds).toEqual(["a", "x", "b"]);
    expect(next.enabledModels.map((m) => m.modelId)).toEqual(["a", "x", "b"]);
  });

  it("disables only the given models and leaves hidden ones alone", () => {
    const next = applyModelsEnabled(start, [model("a")], false);
    expect(next.enabledModelIds).toEqual(["x"]);
    expect(next.enabledModels.map((m) => m.modelId)).toEqual(["x"]);
  });
});

describe("getShownSelection", () => {
  it("is all when every shown row is enabled", () => {
    expect(getShownSelection([{ isEnabled: true }, { isEnabled: true }])).toBe("all");
  });

  it("is some when only part of the shown rows is enabled", () => {
    expect(getShownSelection([{ isEnabled: false }, { isEnabled: true }])).toBe("some");
  });

  it("is none when no shown row is enabled or nothing is shown", () => {
    expect(getShownSelection([{ isEnabled: false }])).toBe("none");
    expect(getShownSelection([])).toBe("none");
  });
});
