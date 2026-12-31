// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { DCPFieldSchemaType } from "../../types/dcp-field-schema-type";
import { generateZodSchema } from "../generate-zod-schema";

const field: DCPFieldSchemaType = {
  type: "tools-config-select",
  name: "__ToolsConfig__Voice",
  direction: "Input",
  defaultValue: [],
};

const schema = generateZodSchema([field]);

const entry = (overrides: Record<string, unknown>) => ({
  tool: "queues",
  credential_name: "",
  actions: [{ action: "get_queue", approval: "auto" }],
  ...overrides,
});

describe("tools config queues validation", () => {
  it("accepts built-in queues with selected queues", () => {
    expect(schema.safeParse({ __ToolsConfig__Voice: [entry({ queues: ["Sales"] })] }).success).toBe(
      true,
    );
  });

  it("rejects built-in queues with empty selected queues", () => {
    expect(schema.safeParse({ __ToolsConfig__Voice: [entry({ queues: [] })] }).success).toBe(false);
  });

  it("accepts a legacy custom tool named queues without a queues field", () => {
    expect(schema.safeParse({ __ToolsConfig__Voice: [entry({})] }).success).toBe(true);
  });
});
