// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { getSetVariableNameError } from "../variable-name-validation.util";

describe("getSetVariableNameError", () => {
  it("reports a missing name", () => {
    expect(getSetVariableNameError("")).toBe("Variable Name is required");
  });

  it("reports names outside the shared variable pattern", () => {
    expect(getSetVariableNameError("1customer")).toBe(
      "Variable Name can contain only letters, numbers, and underscores, and must start with a letter or underscore.",
    );
    expect(getSetVariableNameError("customer name")).toBe(
      "Variable Name can contain only letters, numbers, and underscores, and must start with a letter or underscore.",
    );
    expect(getSetVariableNameError("customer-name")).toBeDefined();
  });

  it("reports reserved names in any case", () => {
    expect(getSetVariableNameError("IsSuccess")).toBe(
      "'IsSuccess' is reserved and cannot be used.",
    );
    expect(getSetVariableNameError("issuccess")).toBe(
      "'issuccess' is reserved and cannot be used.",
    );
    expect(getSetVariableNameError("STATUS")).toBe("'STATUS' is reserved and cannot be used.");
    expect(getSetVariableNameError("statusmessage")).toBe(
      "'statusmessage' is reserved and cannot be used.",
    );
  });

  it("accepts valid non-reserved names", () => {
    expect(getSetVariableNameError("customer_name")).toBeUndefined();
    expect(getSetVariableNameError("_index")).toBeUndefined();
    expect(getSetVariableNameError("Order2")).toBeUndefined();
  });
});
