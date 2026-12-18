import { describe, expect, it } from "vitest";

import { DCPFieldSchemaType } from "../../types/dcp-field-schema-type";
import { getDefaultValuesForForm } from "../get-default-values-for-form";

const field = (name: string): DCPFieldSchemaType => ({
  type: "text",
  name,
  direction: "Input",
  defaultValue: undefined,
});

describe("getDefaultValuesForForm", () => {
  it("drops dead sampling keys from a saved model config without mutating it", () => {
    const saved = {
      provider: "openai",
      model: "gpt-4o-mini",
      temperature: 0.3,
      top_p: 0.9,
      max_output_tokens: 100,
    };

    const values = getDefaultValuesForForm(
      [field("__ModelConfig__Conversation")],
      [{ key: "__ModelConfig__Conversation", value: saved }],
      [],
    );

    expect(values["__ModelConfig__Conversation"]).toEqual({
      provider: "openai",
      model: "gpt-4o-mini",
      max_output_tokens: 100,
    });
    expect(saved.temperature).toBe(0.3);
    expect(saved.top_p).toBe(0.9);
  });

  it("leaves values that are not model configs untouched", () => {
    const values = getDefaultValuesForForm(
      [field("Prompt"), field("__ModelConfig__Voice")],
      [
        { key: "Prompt", value: { temperature: 0.3, words: ["a"] } },
        { key: "__ModelConfig__Voice", value: { provider: "openai" } },
      ],
      [],
    );

    expect(values["Prompt"]).toEqual({ temperature: 0.3, words: ["a"] });
    expect(values["__ModelConfig__Voice"]).toEqual({ provider: "openai" });
  });
});
