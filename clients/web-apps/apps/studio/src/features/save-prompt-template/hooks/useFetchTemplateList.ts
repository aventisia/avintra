import { useQuery } from "@tanstack/react-query";

import { getTemplatesList } from "../apis/prompt-template-apis";

/**
 * Custom hook to fetch template list using react query.
 * @param enabled - Whether to fetch the template list.
 * @returns An object containing the fetched data, isFetching flag, and isLoading flag.
 */
export const useFetchTemplateList = (enabled = true) => {
  // Get template details using react query
  const { data, isFetching, isLoading, refetch } = useQuery({
    queryKey: ["PROMPT_TEMPLATES"],
    queryFn: () => getTemplatesList("Prompt"),
    enabled,
  });

  // Return isFetching and isLoading flag
  return { data, isFetching, isLoading, refetch };
};
