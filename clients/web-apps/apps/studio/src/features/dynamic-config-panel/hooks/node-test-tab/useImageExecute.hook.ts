import { toast } from "@avplatform/ui/sonner";
import { useShallow } from "zustand/react/shallow";

import { ImageRequestDto } from "@/features/dynamic-config-panel/dtos/image-model.dto";
import { useExecuteImageMutation } from "@/features/dynamic-config-panel/hooks/useExecuteImageMutation.hook";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { getModelConfig } from "../../utils/ai-node-config-helper";
import {
  IMAGE_REFERENCE_LIMIT_MESSAGE,
  IMAGE_REFERENCE_MAX_COUNT,
  IMAGE_REFERENCE_MAX_TOTAL_BYTES,
} from "../../utils/image-reference.util";
import { useResetOnTestTabOpen } from "./useResetOnTestTabOpen";

/** Owns Image AI test execution: reference-image handling and the mutation itself. */
export function useImageExecute(formData: Record<string, unknown>) {
  const { currentFlow } = useCurrentFlowStore(
    useShallow((state) => ({ currentFlow: state.currentFlow })),
  );
  const mutation = useExecuteImageMutation();
  useResetOnTestTabOpen(mutation.reset);

  async function buildPayload(
    prompt: string,
    referenceImages: string[],
  ): Promise<ImageRequestDto | null> {
    const modelConfigData = getModelConfig(formData);
    if (!modelConfigData) {
      toast.error("Model configuration is missing");
      return null;
    }

    return {
      provider: modelConfigData.config.provider,
      model: modelConfigData.config.model,
      prompt: prompt.trim(),
      reference_images: referenceImages,
      size: (formData["ImageSize"] as string) || null,
      quality: (formData["ImageQuality"] as string) || null,
      credential_name: modelConfigData.config.credential_name?.trim() || null,
      ref_id: currentFlow.id,
      ref_name: currentFlow.name,
      ref_type: "Agent",
      action: "AgentExecution",
    };
  }

  async function execute(prompt: string, referenceImages: string[]) {
    if (!prompt.trim()) {
      toast.error("Enter a prompt first.");
      return;
    }
    if (
      referenceImages.length > IMAGE_REFERENCE_MAX_COUNT ||
      estimatedDataUrlBytes(referenceImages) > IMAGE_REFERENCE_MAX_TOTAL_BYTES
    ) {
      toast.error(IMAGE_REFERENCE_LIMIT_MESSAGE);
      return;
    }
    const payload = await buildPayload(prompt, referenceImages);
    if (!payload) return;
    mutation.mutate(payload);
  }

  return { ...mutation, execute };
}

/** Estimates decoded bytes of data-URL references without decoding them. */
function estimatedDataUrlBytes(dataUrls: string[]): number {
  return dataUrls.reduce((total, dataUrl) => {
    const payload = dataUrl.split(",", 2)[1] ?? "";
    return total + Math.floor((payload.length * 3) / 4);
  }, 0);
}
