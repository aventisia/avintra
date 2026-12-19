import { describe, expect, it } from "vitest";

import { formatOperationName } from "../tool-operations.util";

describe("formatOperationName", () => {
  it("uppercases the id and replaces dots with underscores", () => {
    expect(formatOperationName("openai.get.models")).toBe("OPENAI_GET_MODELS");
  });

  it("leaves an id without dots uppercased only", () => {
    expect(formatOperationName("listModels")).toBe("LISTMODELS");
  });

  it("keeps dashes and underscores", () => {
    expect(formatOperationName("get-user_by.id")).toBe("GET-USER_BY_ID");
  });

  it("returns an empty string for an empty id", () => {
    expect(formatOperationName("")).toBe("");
  });
});
