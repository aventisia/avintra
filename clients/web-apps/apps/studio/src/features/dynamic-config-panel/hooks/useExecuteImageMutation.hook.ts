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
 * Keeps the readable provider message for the test screen; the screen renders
 * it inline, so no error toast here.
 */
export const useExecuteImageMutation = () => {
  const { isPending, mutate, isSuccess, data, error, reset } = useMutation({
    mutationFn: generateImageResponse,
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
