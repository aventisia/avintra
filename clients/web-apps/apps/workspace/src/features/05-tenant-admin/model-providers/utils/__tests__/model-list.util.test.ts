import { describe, expect, it } from "vitest";

import { LlmModelInfoDto } from "../../dtos/llm-provider-v2-dto";
import {
  applyModelsEnabled,
  getShownSelection,
  listVisibleModels,
  orderPinnedFirst,
} from "../model-list.util";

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

describe("listVisibleModels", () => {
  it("shows the whole catalog in the All view and filters it by search", () => {
    const all = listVisibleModels({
      models: catalog,
      enabledModelIds: [],
      view: "all",
      search: "",
    });
    expect(ids(all)).toEqual(["a", "b", "c", "d"]);
    const searched = listVisibleModels({
      models: catalog,
      enabledModelIds: [],
      view: "all",
      search: "embed",
    });
    expect(ids(searched)).toEqual(["b"]);
  });

  it("shows only enabled models in the Enabled view, in catalog order", () => {
    const enabled = listVisibleModels({
      models: catalog,
      enabledModelIds: ["c", "a"],
      view: "enabled",
      search: "",
    });
    expect(ids(enabled)).toEqual(["a", "c"]);
  });

  it("keeps enabled models missing from the catalog in the Enabled view only", () => {
    const input = { models: catalog, enabledModelIds: ["a", "gone"], search: "" };
    expect(ids(listVisibleModels({ ...input, view: "enabled" }))).toEqual(["a", "gone"]);
    expect(ids(listVisibleModels({ ...input, view: "all" }))).toEqual(["a", "b", "c", "d"]);
  });

  it("narrows the Enabled view by search", () => {
    const enabled = listVisibleModels({
      models: catalog,
      enabledModelIds: ["a", "b"],
      view: "enabled",
      search: "embed",
    });
    expect(ids(enabled)).toEqual(["b"]);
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
  it("is all when every shown model is enabled, ignoring hidden enabled ones", () => {
    expect(getShownSelection([model("a"), model("b")], ["a", "b", "z"])).toBe("all");
  });

  it("is some when only part of the shown models is enabled", () => {
    expect(getShownSelection([model("a"), model("b")], ["b"])).toBe("some");
  });

  it("is none when no shown model is enabled or nothing is shown", () => {
    expect(getShownSelection([model("a")], ["z"])).toBe("none");
    expect(getShownSelection([], ["a"])).toBe("none");
  });
});
