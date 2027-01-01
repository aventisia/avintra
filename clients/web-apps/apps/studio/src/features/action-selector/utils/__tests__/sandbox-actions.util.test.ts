import { describe, expect, it } from "vitest";

import { PrimaryCategoryType } from "../../types/primary-category-type";
import { filterSandboxActions } from "../sandbox-actions.util.ee";

const categories = [
  {
    label: "Data Engineering",
    actionCategories: [
      { label: "Scripting", actions: [{ name: "RunSandboxPythonNode" }] },
      { label: "Data Quality", actions: [{ name: "FillNullsNode" }] },
    ],
  },
] as unknown as PrimaryCategoryType[];

const labels = (isSandboxAvailable: boolean) =>
  filterSandboxActions(categories, isSandboxAvailable)[0].actionCategories.map((c) => c.label);

describe("filterSandboxActions", () => {
  it("keeps the Python step where the sandbox can run", () => {
    expect(labels(true)).toEqual(["Scripting", "Data Quality"]);
  });

  it("drops the Python step and its empty category where it cannot", () => {
    expect(labels(false)).toEqual(["Data Quality"]);
  });
});
