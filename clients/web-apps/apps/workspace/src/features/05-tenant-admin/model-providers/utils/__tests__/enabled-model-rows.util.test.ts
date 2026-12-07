import { ModelCapabilityEnum } from "@avplatform/ui/enums";
import { describe, expect, it } from "vitest";

import { withEnabledModelRows } from "../enabled-model-rows.util";

describe("withEnabledModelRows", () => {
  it("adds a row for a saved enabled model the provider list lacks, ahead of the listed models", () => {
    const rows = withEnabledModelRows(
      [{ id: "openai/gpt-4o", capability: "text" }],
      [{ modelId: "old/retired", capability: ModelCapabilityEnum.ImageGeneration }],
    );

    expect(rows).toEqual([
      { id: "old/retired", capability: "ImageGeneration" },
      { id: "openai/gpt-4o", capability: "text" },
    ]);
  });

  it("does not duplicate a saved enabled model the provider list returns", () => {
    const listed = { id: "openai/gpt-4o", capability: "text" };

    expect(
      withEnabledModelRows(
        [listed],
        [{ modelId: "openai/gpt-4o", capability: ModelCapabilityEnum.Text }],
      ),
    ).toEqual([listed]);
  });

  it("keeps only the enabled rows when the provider list failed to load", () => {
    expect(withEnabledModelRows([], [{ modelId: "old/retired", capability: null }])).toEqual([
      { id: "old/retired", capability: null },
    ]);
  });
});
