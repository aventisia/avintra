import { NodeInputType, NodeOutputType } from "@/types/node-data-type";

import { DCPFieldSchemaType } from "..";

export function getDefaultValuesForForm(
  nodeConfig: DCPFieldSchemaType[],
  inputs: NodeInputType[],
  outputs: NodeOutputType[],
): Record<string, unknown> {
  const inputMap = Object.fromEntries(inputs.map((i) => [i.key, i.value]));
  const outputMap = Object.fromEntries(outputs.map((o) => [o.key, o.value]));

  const defaultValues: Record<string, unknown> = {};

  for (const field of nodeConfig) {
    const key = field.name;

    if (field.direction === "Input") {
      // Prefer input value from nodeData, fallback to field defaultValue
      const value = withoutSamplingKeys(inputMap[key] ?? field.defaultValue);
      // IMPORTANT NOTE: a field array keeps the previous node's rows when the form resets to a non-array.
      defaultValues[key] = field.type === "name-value-list" && !Array.isArray(value) ? [] : value;
    } else if (field.direction === "Output") {
      // Prefer output value from nodeData, fallback to field defaultValue
      defaultValues[key] = outputMap[key] ?? field.defaultValue;
    }
  }

  return defaultValues;
}

// IMPORTANT NOTE: model configs saved before sampling settings were removed still carry the dead keys; drop them so re-saving stops writing them back.
function withoutSamplingKeys(value: unknown): unknown {
  if (!value || typeof value !== "object" || Array.isArray(value)) return value;
  if (!("provider" in value) || !("model" in value)) return value;

  const copy = { ...(value as Record<string, unknown>) };
  delete copy.temperature;
  delete copy.top_p;
  return copy;
}
