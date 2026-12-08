import { formatCapabilityLabel } from "@avplatform/ui/utils/model-capability.util";

import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";

const toLabels = (values: unknown): string[] =>
  Array.isArray(values)
    ? values
        .filter((value): value is string => typeof value === "string")
        .map((value) => formatCapabilityLabel(value) ?? value)
    : [];

/**
 * The input modalities a model accepts as readable labels. Reads `supported_modalities` from the
 * model's metadata and, when it is absent, falls back to what the model's flags imply.
 */
export const getModelModalities = (model: LlmModelInfoDto): string[] => {
  const fromMetadata = toLabels(model.metadata?.supported_modalities);
  if (fromMetadata.length > 0) return fromMetadata;

  return [
    model.capability === "text" && "Text",
    model.supports_vision && "Image",
    model.supports_pdf_input && "PDF",
  ].filter((label): label is string => Boolean(label));
};
