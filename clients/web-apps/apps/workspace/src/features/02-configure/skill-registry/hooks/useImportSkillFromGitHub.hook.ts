import { useMutation, useQueryClient } from "@tanstack/react-query";

import { importSkillFromGitHub } from "../apis/skill-registry.apis";
import { DATA_QUERY_KEY } from "../constants";
import { ImportSkillFromGitHubDto } from "../dtos/import-skill-from-github.dto";
import { useTableTab } from "./useTableTab.hook";

/**
 * Custom hook for importing a skill from a public GitHub location.
 */
export const useImportSkillFromGitHub = () => {
  const queryClient = useQueryClient();
  const { queryKey } = useTableTab();

  const mutation = useMutation({
    mutationFn: (importDto: ImportSkillFromGitHubDto) => importSkillFromGitHub(importDto),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey });
      await queryClient.invalidateQueries({ queryKey: DATA_QUERY_KEY });
    },
  });

  return mutation;
};
