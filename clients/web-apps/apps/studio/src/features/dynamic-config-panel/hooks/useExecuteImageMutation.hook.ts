import { toast } from "@avplatform/ui/sonner";
import { useMutation } from "@tanstack/react-query";

import { generateImageResponse } from "../apis/llm-pipelines-apis";
import { trimImageErrorToFirstSentence } from "../utils/image-reference.util";

function readableError(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } } | undefined)?.response
    ?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return trimImageErrorToFirstSentence(detail);
  if (error instanceof Error && error.message) return trimImageErrorToFirstSentence(error.message);
  return String(error);
}

/**
 * Hook to handle image generation/editing mutation.
 * Shows the readable provider message on failure and keeps it for the test screen.
 */
export const useExecuteImageMutation = () => {
  const { isPending, mutate, isSuccess, data, error, reset } = useMutation({
    mutationFn: generateImageResponse,

    onError: (mutationError) => {
      toast.error(readableError(mutationError));
    },
  });

  return {
    isPending,
    mutate,
    isSuccess,
    data,
    errorMessage: error ? readableError(error) : null,
    reset,
  };
};
