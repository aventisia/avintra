import { describe, expect, it } from "vitest";

import { filterCredentialOptions } from "../credential-picker/credential-picker.util";

const options = [
  { value: "prod", label: "OpenAI production", description: "Billing key" },
  { value: "dev", label: "OpenAI development" },
  { value: "gmail", label: "Gmail support", description: "Shared inbox" },
];

describe("filterCredentialOptions", () => {
  it("returns every credential when the search is empty", () => {
    expect(filterCredentialOptions(options, "  ")).toEqual(options);
  });

  it("matches the name without regard to case", () => {
    expect(filterCredentialOptions(options, "openai")).toHaveLength(2);
  });

  it("matches the description as well", () => {
    expect(filterCredentialOptions(options, "billing").map((option) => option.value)).toEqual([
      "prod",
    ]);
  });

  it("returns nothing when no credential matches", () => {
    expect(filterCredentialOptions(options, "anthropic")).toEqual([]);
  });
});
