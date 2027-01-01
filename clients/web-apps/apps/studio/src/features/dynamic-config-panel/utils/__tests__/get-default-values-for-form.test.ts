// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { UseFieldArrayReturn, UseFormReturn, useFieldArray, useForm } from "react-hook-form";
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

  it("clears the previous step's rows when a name/value list has no saved rows", () => {
    const list: DCPFieldSchemaType = {
      type: "name-value-list",
      name: "Inputs",
      direction: "Input",
      defaultValue: "",
    };
    Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
    let form!: UseFormReturn;
    let rows!: UseFieldArrayReturn;
    const Probe = () => {
      form = useForm();
      rows = useFieldArray({ control: form.control, name: "Inputs" });
      return null;
    };
    const root = createRoot(document.createElement("div"));
    act(() => root.render(createElement(Probe)));

    act(() =>
      form.reset(getDefaultValuesForForm([list], [{ key: "Inputs", value: [{ name: "a" }] }], [])),
    );
    expect(rows.fields).toHaveLength(1);

    for (const inputs of [[], [{ key: "Inputs", value: "" }]]) {
      act(() => form.reset(getDefaultValuesForForm([list], inputs, [])));
      expect(rows.fields).toHaveLength(0);
    }

    act(() => root.unmount());
  });
});
