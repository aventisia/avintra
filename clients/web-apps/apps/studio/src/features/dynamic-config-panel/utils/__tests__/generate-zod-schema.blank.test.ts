// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { DCPFieldSchemaType } from "../../types/dcp-field-schema-type";
import { generateZodSchema } from "../generate-zod-schema";

const field = (
  type: DCPFieldSchemaType["type"],
  name: string,
  defaultValue: "",
): DCPFieldSchemaType => ({
  type,
  name,
  direction: "Input",
  defaultValue,
});

describe("generateZodSchema with blank defaults", () => {
  const schema = generateZodSchema([field("number", "n", ""), field("checkbox", "store", "")]);

  it("accepts untouched optional numbers and checkboxes", () => {
    expect(schema.safeParse({ n: "", store: "" }).success).toBe(true);
  });

  it("reads a typed number and rejects text", () => {
    expect(schema.parse({ n: "5", store: true })).toEqual({ n: 5, store: true });
    expect(schema.safeParse({ n: "five", store: false }).success).toBe(false);
  });
});

describe("generateZodSchema with a name and value list", () => {
  const schema = generateZodSchema([field("name-value-list", "inputs", "")]);

  it("accepts an untouched list and keeps each row's value as saved", () => {
    expect(schema.parse({ inputs: "" })).toEqual({ inputs: [] });
    const rows = [{ name: "mail", value: "{{Email}}" }];
    expect(schema.parse({ inputs: rows })).toEqual({ inputs: rows });
  });
});
