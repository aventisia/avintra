import { toast } from "@avplatform/ui/sonner";
import { useShallow } from "zustand/react/shallow";

import { ImageRequestDto } from "@/features/dynamic-config-panel/dtos/image-model.dto";
import { useExecuteImageMutation } from "@/features/dynamic-config-panel/hooks/useExecuteImageMutation.hook";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getModelConfig } from "../../utils/ai-node-config-helper";
import {
  IMAGE_EMPTY_PROMPT_MESSAGE,
  IMAGE_REFERENCE_LIMIT_MESSAGE,
  IMAGE_REFERENCE_MAX_COUNT,
  IMAGE_REFERENCE_MAX_TOTAL_BYTES,
  isDataUrlReference,
  validateImageReferenceUrl,
} from "../../utils/image-reference.util";
import { useResetOnTestTabOpen } from "./useResetOnTestTabOpen";

/** Owns Image AI test execution: reference-image handling and the mutation itself. */
export function useImageExecute(formData: Record<string, unknown>) {
  const { currentFlow } = useCurrentFlowStore(
    useShallow((state) => ({ currentFlow: state.currentFlow })),
  );
  const mutation = useExecuteImageMutation();
  useResetOnTestTabOpen(mutation.reset);

  function buildPayload(prompt: string, referenceImages: string[]): ImageRequestDto | null {
    const modelConfigData = getModelConfig(formData);
    if (!modelConfigData) return null;

    // IMPORTANT NOTE: Aspect Ratio and Quality are hidden for the Analyse
    // operation, so never send stale values from a previous Generate setup.
    const isAnalyse = String(formData["Operation"] ?? "generate").toLowerCase() === "analyse";
    return {
      provider: modelConfigData.config.provider,
      model: modelConfigData.config.model,
      prompt: prompt.trim(),
      operation: isAnalyse ? "analyse" : "generate",
      reference_images: referenceImages,
      size: isAnalyse ? null : (formData["ImageSize"] as string) || null,
      quality: isAnalyse ? null : (formData["ImageQuality"] as string) || null,
      credential_name: modelConfigData.config.credential_name?.trim() || null,
      ref_id: currentFlow.id,
      ref_name: currentFlow.name,
      ref_type: "Agent",
      action: "AgentExecution",
    };
  }

  function execute(prompt: string, referenceImages: string[]) {
    if (!prompt.trim()) {
      toast.error(IMAGE_EMPTY_PROMPT_MESSAGE);
      return;
    }
    const invalidUrlMessage = referenceImages
      .filter((reference) => !isDataUrlReference(reference))
      .map(validateImageReferenceUrl)
      .find((message) => message !== null);
    if (invalidUrlMessage) {
      toast.error(invalidUrlMessage);
      return;
    }
    if (
      referenceImages.length > IMAGE_REFERENCE_MAX_COUNT ||
      estimatedDataUrlBytes(referenceImages) > IMAGE_REFERENCE_MAX_TOTAL_BYTES
    ) {
      toast.error(IMAGE_REFERENCE_LIMIT_MESSAGE);
      return;
    }
    const payload = buildPayload(prompt, referenceImages);
    if (!payload) {
      toast.error("Select a provider, model and credential before running");
      return;
    }
    mutation.mutate(payload);
  }

  return { ...mutation, buildPayload, execute };
}

/** Estimates decoded bytes of inline references without decoding them; remote URLs are capped on the server. */
function estimatedDataUrlBytes(references: string[]): number {
  return references.reduce((total, reference) => {
    if (!isDataUrlReference(reference)) return total;
    const payload = reference.split(",", 2)[1] ?? "";
    return total + Math.floor((payload.length * 3) / 4);
  }, 0);
}
